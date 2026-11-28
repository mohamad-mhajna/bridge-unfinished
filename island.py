"""
The island: a small pill at the top-center of the screen. In v1 it is the whole app.

  ● Off  [Ctrl Alt B]   grey: click it or press the hotkey to turn on
  ● Starting            amber: loading models
  ● Arabic to Hebrew    green: on, waiting for you to talk (shows your language pair)
  ● Listening           green, grows with your real mic level
  ● Translating         amber: working on your sentence
  ● error message       red
  [expanded]          what you said above what they heard, each in its own script and direction

Left-click: turn on or off (on an open translation: close it).   Right-click: menu.

Design follows unslop by Damir Sokolovsky (@heydamir), CC BY 4.0:
one graphite ramp, three text roles, a status dot as the only color in the chrome,
fonts drawn for each script, a 4px grid and a single easing curve.
"""
import collections
import glob
import os
import queue
import sys
import time
import tkinter as tk
import tkinter.font as tkfont

from PIL import Image, ImageDraw, ImageTk

import config
from languages import CODES, LANGS, mark_order, pair_label

# ── tokens ────────────────────────────────────────────────────────────
KEY = "#010203"                 # this exact color becomes see-through on Windows
KEY_RGB = (1, 2, 3)
SURFACE = "#0f0f10"             # graphite, deepest surface
HAIRLINE = "#202021"            # primary text at 8% on the surface
RAISED = "#232325"              # keycap surface
PRIMARY = "#ededed"
SECONDARY = "#a1a1a6"
MUTED = "#85858b"
# Status dot colors, toned down to sit inside the graphite palette
GREEN = "#4cc38a"
AMBER = "#e0a03a"
NEGATIVE = "#e5484d"
DOT = {"off": MUTED, "loading": AMBER, "idle": GREEN, "listening": GREEN, "thinking": AMBER, "error": NEGATIVE}

TOP = 12                        # distance from the top of the screen
COMPACT_H = 36
PAD_X = 16
GAP = 8
EXPANDED_W, EXPANDED_H = 544, 88
EXPANDED_PAD = 20
EXPANDED_RADIUS = 24

EASE = (0.22, 1, 0.36, 1)       # one curve for everything
RESIZE_MS = 360
HIDE_MS = 300
FADE_MS = 160

# Fonts drawn for each script (Noto, SIL OFL, see fonts/OFL.txt). Falls back to Segoe UI if missing.
_RES = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(_RES, "fonts")


def load_bundled_fonts():
    """Make the fonts in ./fonts usable by this process only (nothing gets installed)."""
    if sys.platform != "win32":
        return
    import ctypes
    for path in glob.glob(os.path.join(FONT_DIR, "*.ttf")):
        ctypes.windll.gdi32.AddFontResourceExW(path, 0x10, 0)   # 0x10 = FR_PRIVATE


load_bundled_fonts()


# ── helpers ───────────────────────────────────────────────────────────
def cubic_bezier(p1x, p1y, p2x, p2y):
    """CSS-style cubic-bezier easing, as a function of t in [0, 1]."""
    def sample(a1, a2, t):
        return ((1 - 3 * a2 + 3 * a1) * t + (3 * a2 - 6 * a1)) * t * t + 3 * a1 * t

    def ease(x):
        if x <= 0:
            return 0.0
        if x >= 1:
            return 1.0
        t = x
        for _ in range(8):   # Newton's method: find t where bezier_x(t) == x
            dx = sample(p1x, p2x, t) - x
            d = (3 * (1 - 3 * p2x + 3 * p1x)) * t * t + 2 * (3 * p2x - 6 * p1x) * t + 3 * p1x
            if abs(dx) < 1e-4 or d == 0:
                break
            t -= dx / d
        return sample(p1y, p2y, min(max(t, 0), 1))
    return ease


ease = cubic_bezier(*EASE)


def mix(c1, c2, a):
    """Blend hex color c1 -> c2 by a (0..1). Used to fade text in on a solid surface."""
    h = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    r = [round(x + (y - x) * a) for x, y in zip(h(c1), h(c2))]
    return "#%02x%02x%02x" % tuple(r)


def pill_image(w, h, radius):
    """Anti-aliased surface with a 1px hairline, drawn 3x and shrunk."""
    s = 3
    img = Image.new("RGB", (w * s, h * s), KEY_RGB)
    d = ImageDraw.Draw(img)
    r = min(radius, h // 2) * s
    d.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=r, fill=HAIRLINE)
    d.rounded_rectangle((s, s, w * s - 1 - s, h * s - 1 - s), radius=r - s, fill=SURFACE)
    return img.resize((w, h), Image.LANCZOS)


def shorten(text, n):
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


# ── the island ────────────────────────────────────────────────────────
class Island:
    def __init__(self, root: tk.Tk, on_toggle=None, on_quit=None, on_open=None, files=None, hotkey="",
                 on_language=None, on_voice_under=None):
        self.root = root
        self.on_voice_under = on_voice_under
        self.on_toggle = on_toggle
        self.on_language = on_language
        self.on_quit = on_quit
        self.on_open = on_open
        self.files = files or {}
        self.keys = [k.strip().capitalize() for k in hotkey.split("+") if k.strip()]
        self.events = queue.Queue()

        root.overrideredirect(True)            # no title bar, no taskbar button
        root.attributes("-topmost", True)
        root.configure(bg=KEY)
        try:
            root.attributes("-transparentcolor", KEY)   # Windows only
        except tk.TclError:
            pass
        self.canvas = tk.Canvas(root, bg=KEY, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._click)
        self.canvas.bind("<Button-3>", self._menu)

        fams = set(tkfont.families(root))
        pick = lambda name: name if name in fams else "Segoe UI"
        self.f_label = tkfont.Font(family=pick("Noto Sans Medium"), size=-14)        # 14px, 500
        self.f_key = tkfont.Font(family=pick("Noto Sans Medium"), size=-11)
        # Bridge Arabic / Bridge Hebrew = Noto Sans Arabic / Hebrew merged with Noto Sans,
        # so digits, names and punctuation inside a sentence never show up as empty boxes
        family = {"ar": pick("Bridge Arabic"), "he": pick("Bridge Hebrew"), "en": pick("Noto Sans Medium")}
        # what you said (secondary) and what they heard (primary). Arabic body text stays >= 15px
        self.f_said = {k: tkfont.Font(family=f, size=-15) for k, f in family.items()}
        self.f_heard = {k: tkfont.Font(family=f, size=-17 if k == "en" else -18) for k, f in family.items()}
        self.f_mark = {"ar": tkfont.Font(family=family["ar"], size=-14),
                       "he": tkfont.Font(family=family["he"], size=-13),
                       "en": tkfont.Font(family=family["en"], size=-12)}
        self.v_speak = tk.StringVar(root, config.I_SPEAK)
        self.v_hear = tk.StringVar(root, config.THEY_HEAR)
        self.v_under = tk.BooleanVar(root, config.ORIGINAL_VOICE_VOLUME > 0)

        self.visible = False
        self.mode = "compact"                  # compact | expanded | hiding
        self.kind = "idle"                     # what the compact pill shows
        self.label = ""
        self.last = None                       # (arabic, hebrew)
        self.levels = collections.deque([0.0] * 4, maxlen=4)

        self.size = (COMPACT_H, COMPACT_H)
        self.anim = None                       # (from_size, to_size, start, duration)
        self.settled_at = 0.0
        self._job = None
        self._pills = {}
        self._img = None
        self._sig = None

        root.withdraw()
        root.after(16, self._loop)

    # ── called from any thread ──
    def post(self, event, data=None):
        self.events.put((event, data))

    # ── events (UI thread) ──
    def _handle(self, event, data):
        if event == "level":
            self.levels.append(float(data))
            return
        if event == "loading":
            self._compact("loading", "Starting")
        elif event in ("on", "idle"):
            self._compact("idle", pair_label(config.I_SPEAK, config.THEY_HEAR))
        elif event == "languages":
            self.v_speak.set(config.I_SPEAK)
            self.v_hear.set(config.THEY_HEAR)
            if self.kind == "idle" and self.mode == "compact":
                self._handle("idle", None)
        elif event == "listening":
            self.levels.extend([0.0] * 4)
            self._compact("listening", "Listening")
        elif event == "thinking":
            self._compact("thinking", "Translating")
        elif event == "result":
            self.last = data
            self._expand(auto_collapse=True)
        elif event == "error":
            self._compact("error", shorten(str(data or "Something went wrong, see the log"), 48))
            self._later(lambda: self._handle("off", None), 6000)
        elif event == "off":
            self._compact("off", "Off")

    def _compact(self, kind, label):
        self._cancel()
        self.mode, self.kind, self.label = "compact", kind, label
        lead = 14
        w = PAD_X + lead + GAP + self.f_label.measure(label) + PAD_X
        if kind == "off" and self.keys:
            w += GAP + self._keycaps_width()
        self._resize((max(96, round(w / 4) * 4), COMPACT_H))   # snap to the 4px grid

    def _expand(self, auto_collapse):
        if not self.last or not config.ISLAND_SHOW_TEXT:
            self._handle("idle", None)
            return
        self._cancel()
        self.mode = "expanded"
        self._resize((EXPANDED_W, EXPANDED_H))
        if auto_collapse:
            self._later(lambda: self._handle("idle", None), int(config.ISLAND_RESULT_SECONDS * 1000))

    def _hide(self):
        if not self.visible:
            return
        self._cancel()
        self.mode = "hiding"
        self._resize((COMPACT_H, COMPACT_H), HIDE_MS)

    def _resize(self, target, duration=RESIZE_MS):
        if not self.visible:
            self.visible = True
            self.size = (COMPACT_H, COMPACT_H)   # grows out of a small circle
            self.root.deiconify()
            self.root.attributes("-topmost", True)
        if target != self.size:
            self.anim = (self.size, target, time.monotonic(), duration / 1000)
        else:
            self.settled_at = time.monotonic()

    def _later(self, fn, ms):
        self._job = self.root.after(ms, fn)

    def _cancel(self):
        if self._job:
            self.root.after_cancel(self._job)
            self._job = None

    # ── mouse ──
    def _click(self, _):
        if self.mode == "expanded":
            self._handle("idle", None)       # first click closes an open translation
        elif self.on_toggle:
            self.on_toggle()

    def _menu(self, e):
        m = tk.Menu(self.root, tearoff=0)
        is_on = self.kind not in ("off", "error")
        shortcut = "+".join(self.keys)
        if self.on_toggle:
            m.add_command(label="Turn off" if is_on else "Turn on", accelerator=shortcut, command=self.on_toggle)
        if self.on_language:
            m.add_separator()
            speak = tk.Menu(m, tearoff=0)
            speak.add_radiobutton(label="Detect automatically", value="auto", variable=self.v_speak,
                                  command=lambda: self.on_language("speak", "auto"))
            for code in CODES:
                speak.add_radiobutton(label=LANGS[code]["name"], value=code, variable=self.v_speak,
                                      command=lambda c=code: self.on_language("speak", c))
            hear = tk.Menu(m, tearoff=0)
            for code in CODES:
                hear.add_radiobutton(label=LANGS[code]["name"], value=code, variable=self.v_hear,
                                     command=lambda c=code: self.on_language("hear", c))
            m.add_cascade(label="I speak", menu=speak)
            m.add_cascade(label="They hear", menu=hear)
        if self.on_voice_under:
            m.add_checkbutton(label="They also hear my voice, quietly", variable=self.v_under,
                              command=lambda: self.on_voice_under(self.v_under.get()))
        m.add_command(label="Status only" if config.ISLAND_SHOW_TEXT else "Show translations",
                      command=self._toggle_text)
        if self.on_open and self.files:
            m.add_separator()
            for name, path in self.files.items():
                m.add_command(label=name, command=lambda p=path: self.on_open(p))
        if self.on_quit:
            m.add_separator()
            m.add_command(label="Quit Bridge", command=self.on_quit)
        m.tk_popup(e.x_root, e.y_root)

    def _toggle_text(self):
        config.ISLAND_SHOW_TEXT = not config.ISLAND_SHOW_TEXT
        if self.mode == "expanded":
            self._handle("idle", None)

    # ── frame loop ──
    def _loop(self):
        while not self.events.empty():
            self._handle(*self.events.get())

        if self.visible:
            now = time.monotonic()
            if self.anim:
                (w0, h0), (w1, h1), start, dur = self.anim
                p = ease((now - start) / dur)
                self.size = (round(w0 + (w1 - w0) * p), round(h0 + (h1 - h0) * p))
                if p >= 1:
                    self.anim = None
                    self.settled_at = now
                    if self.mode == "hiding":
                        self.visible = False
                        self._sig = None
                        self.root.withdraw()
            if self.visible:
                fade = 0.0 if self.anim else min(1.0, (now - self.settled_at) / (FADE_MS / 1000))
                self._draw(fade)
        self.root.after(16, self._loop)

    def _draw(self, fade):
        w, h = self.size
        levels = tuple(round(x, 2) for x in self.levels) if self.kind == "listening" else ()
        sig = (w, h, round(fade, 2), self.mode, self.kind, self.label, self.last, levels)
        if sig == self._sig:
            return            # nothing changed: no redraw, no CPU
        self._sig = sig

        x = (self.root.winfo_screenwidth() - w) // 2
        self.root.geometry(f"{w}x{h}+{x}+{TOP}")
        c = self.canvas
        c.delete("all")
        radius = EXPANDED_RADIUS if self.mode == "expanded" else COMPACT_H // 2
        key = (w, h, radius)
        if key not in self._pills:
            if len(self._pills) > 48:
                self._pills.clear()          # animation frames pile up; keep it small
            self._pills[key] = ImageTk.PhotoImage(pill_image(w, h, radius))
        self._img = self._pills[key]
        c.create_image(0, 0, image=self._img, anchor="nw")
        if self.anim or self.mode == "hiding":
            return            # content appears once the shape has stopped moving
        ink = lambda color: mix(SURFACE, color, fade)

        if self.mode == "compact":
            cy = h // 2
            lx = PAD_X
            # the status dot; while listening its size follows your real mic level
            r = 4
            if self.kind == "listening":
                r = 4 + round(self.levels[-1] * 3)
            dx = lx + 7
            c.create_oval(dx - r, cy - r, dx + r, cy + r, fill=ink(DOT.get(self.kind, MUTED)), outline="")
            lead = 14
            color = PRIMARY if self.kind in ("idle", "listening", "error") else SECONDARY
            tx = lx + lead + GAP
            c.create_text(tx, cy, text=self.label, fill=ink(color), font=self.f_label, anchor="w")
            if self.kind == "off" and self.keys:
                self._keycaps(tx + self.f_label.measure(self.label) + GAP, cy, fade)
        else:
            src, said, dst, heard = self.last
            # each line sits on its own script's side: right for Arabic and Hebrew, left for English.
            # The mark takes the other side of what they heard, so it never collides with it
            rtl = LANGS[dst]["rtl"]
            self._mark(EXPANDED_PAD if rtl else w - EXPANDED_PAD - 28, 28, ink(MUTED), src, dst)
            for y, lang, text, font, color, n in ((28, src, said, self.f_said, SECONDARY, 64),
                                                  (60, dst, heard, self.f_heard, PRIMARY, 44)):
                right_side = LANGS[lang]["rtl"]
                x = w - EXPANDED_PAD if right_side else EXPANDED_PAD
                if not right_side and lang == src and rtl:
                    x = EXPANDED_PAD + 28 + GAP * 2      # English source next to the mark, not on it
                if right_side and not rtl and lang == src:
                    x = w - EXPANDED_PAD - 28 - GAP * 2
                c.create_text(x, y, text=shorten(text, n), fill=ink(color), font=font[lang],
                              anchor="e" if right_side else "w")

    def _mark(self, x, cy, color, src, dst):
        """The signature: the two languages' letters joined by a hairline, e.g. א—ع.
        It reads in the direction of the language being produced (see languages.mark_order)."""
        c = self.canvas
        left, right = mark_order(src, dst)
        lang_of = {LANGS[k]["mark"]: k for k in LANGS}
        c.create_text(x + 4, cy, text=left, fill=color, font=self.f_mark[lang_of[left]], anchor="center")
        c.create_line(x + 10, cy, x + 18, cy, fill=color, width=1)
        c.create_text(x + 24, cy, text=right, fill=color, font=self.f_mark[lang_of[right]], anchor="center")

    def _keycaps_width(self):
        return sum(self.f_key.measure(k) + 12 for k in self.keys) + 4 * (len(self.keys) - 1)

    def _keycaps(self, x, cy, fade):
        """The hotkey as small keycaps, so people learn it from the pill itself."""
        c = self.canvas
        for k in self.keys:
            w = self.f_key.measure(k) + 12
            self._round_rect(x, cy - 10, x + w, cy + 10, 5, fill=mix(SURFACE, RAISED, fade),
                             outline=mix(SURFACE, HAIRLINE, fade))
            c.create_text(x + w / 2, cy, text=k, fill=mix(SURFACE, MUTED, fade), font=self.f_key)
            x += w + 4

    def _round_rect(self, x1, y1, x2, y2, r, **kw):
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
               x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.canvas.create_polygon(pts, smooth=True, **kw)
