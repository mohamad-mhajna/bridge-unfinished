"""
The island: a small pill at the top-center of the screen. In v1 it is the whole app.

  ● Off  [Ctrl Alt B]   grey: click it or press the hotkey to turn on
  ● Starting            amber: loading models
  ● Arabic to Hebrew    green: on, waiting for you to talk. Hover it for a Swap button
  ● Listening           green, grows with your real mic level
  ● Translating         amber: working on your sentence
  ● Speaking ▬▬▬──      green: the translation is playing, with its progress
  ● error message       red
  [expanded]            what you said above what they heard, how long it took, and the playback progress

Left-click: turn on or off (on an open translation: close it).   Right-click: menu.

Smoothness: the window never resizes (moving a transparent window is what made it stutter).
Only the pill's pieces move inside it: four corner images rendered once per radius, plus
rectangles and lines that just get new coordinates each frame. Frames run on a 1 ms timer.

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
KEY = "#010203"                 # this exact color becomes see-through (and click-through) on Windows
KEY_RGB = (1, 2, 3)
SURFACE = "#0f0f10"             # graphite, deepest surface
HAIRLINE = "#202021"            # primary text at 8% on the surface
RAISED = "#232325"              # keycap / chip surface
PRIMARY = "#ededed"
SECONDARY = "#a1a1a6"
MUTED = "#85858b"
GREEN = "#4cc38a"               # status colors, toned down to sit inside the graphite palette
AMBER = "#e0a03a"
NEGATIVE = "#e5484d"
DOT = {"off": MUTED, "loading": AMBER, "idle": GREEN, "listening": GREEN, "thinking": AMBER,
       "speaking": GREEN, "error": NEGATIVE}

TOP = 12                        # distance from the top of the screen
COMPACT_H = 36
COMPACT_R = 18
PAD_X = 16
GAP = 8
EXPANDED_W, EXPANDED_H = 544, 88
EXPANDED_PAD = 20
EXPANDED_R = 24
WIN_W, WIN_H = EXPANDED_W + 32, TOP + EXPANDED_H + 12      # fixed: big enough for every state

EASE = (0.22, 1, 0.36, 1)       # one curve for everything
RESIZE_MS = 360
HIDE_MS = 300
FADE_MS = 160
FRAME_MS = 8                    # while something moves
IDLE_MS = 60                    # while nothing moves: barely any CPU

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


def precise_timer():
    """Windows ticks timers every ~15.6 ms by default, so 60 fps frames land unevenly (judder).
    Ask for 1 ms resolution while Bridge runs."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.winmm.timeBeginPeriod(1)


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


def corner_image(r, which):
    """One anti-aliased quarter of a circle with the hairline ring: 0 top-left, 1 top-right,
    2 bottom-right, 3 bottom-left. Rendered at 4x and shrunk."""
    s = 4
    img = Image.new("RGB", (2 * r * s, 2 * r * s), KEY_RGB)
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, 2 * r * s - 1, 2 * r * s - 1), fill=HAIRLINE)
    d.ellipse((s, s, 2 * r * s - 1 - s, 2 * r * s - 1 - s), fill=SURFACE)
    img = img.resize((2 * r, 2 * r), Image.LANCZOS)
    box = {0: (0, 0, r, r), 1: (r, 0, 2 * r, r), 2: (r, r, 2 * r, 2 * r), 3: (0, r, r, 2 * r)}[which]
    return img.crop(box)


def shorten(text, n):
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1] + "…"


class Pill:
    """The pill as canvas pieces. Moving it is only coordinate updates, so it's cheap every frame."""

    def __init__(self, canvas):
        self.c = canvas
        self._images = {}
        self.corners = [canvas.create_image(0, 0, anchor="nw") for _ in range(4)]
        self.fills = [canvas.create_rectangle(0, 0, 0, 0, fill=SURFACE, outline="") for _ in range(3)]
        self.edges = [canvas.create_line(0, 0, 0, 0, fill=HAIRLINE) for _ in range(4)]
        self._last = None

    def _corner(self, r, which):
        if (r, which) not in self._images:
            self._images[(r, which)] = ImageTk.PhotoImage(corner_image(r, which))
        return self._images[(r, which)]

    def place(self, x0, y0, w, h, r):
        r = max(4, min(int(r), h // 2, w // 2))
        if (x0, y0, w, h, r) == self._last:
            return
        self._last = (x0, y0, w, h, r)
        x1, y1 = x0 + w, y0 + h
        c = self.c
        for i, (px, py) in enumerate(((x0, y0), (x1 - r, y0), (x1 - r, y1 - r), (x0, y1 - r))):
            c.itemconfigure(self.corners[i], image=self._corner(r, i))
            c.coords(self.corners[i], px, py)
        c.coords(self.fills[0], x0 + r, y0 + 1, x1 - r, y1 - 1)       # middle column
        c.coords(self.fills[1], x0 + 1, y0 + r, x0 + r, y1 - r)       # left band
        c.coords(self.fills[2], x1 - r, y0 + r, x1 - 1, y1 - r)       # right band
        c.coords(self.edges[0], x0 + r, y0, x1 - r, y0)
        c.coords(self.edges[1], x0 + r, y1 - 1, x1 - r, y1 - 1)
        c.coords(self.edges[2], x0, y0 + r, x0, y1 - r)
        c.coords(self.edges[3], x1 - 1, y0 + r, x1 - 1, y1 - r)


# ── the island ────────────────────────────────────────────────────────
class Island:
    def __init__(self, root: tk.Tk, on_toggle=None, on_quit=None, on_open=None, files=None, hotkey="",
                 on_language=None, on_voice_under=None, on_swap=None):
        self.root = root
        self.on_toggle = on_toggle
        self.on_quit = on_quit
        self.on_open = on_open
        self.on_language = on_language
        self.on_voice_under = on_voice_under
        self.on_swap = on_swap
        self.files = files or {}
        self.keys = [k.strip().capitalize() for k in hotkey.split("+") if k.strip()]
        self.events = queue.Queue()

        precise_timer()
        root.overrideredirect(True)            # no title bar, no taskbar button
        root.attributes("-topmost", True)
        root.configure(bg=KEY)
        try:
            root.attributes("-transparentcolor", KEY)   # Windows only
        except tk.TclError:
            pass
        self.canvas = tk.Canvas(root, bg=KEY, highlightthickness=0, bd=0, width=WIN_W, height=WIN_H)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self._click)
        self.canvas.bind("<Button-3>", self._menu)
        self.canvas.bind("<Motion>", self._motion)
        self.canvas.bind("<Leave>", lambda e: self._set_hover(False))
        self.pill = Pill(self.canvas)

        fams = set(tkfont.families(root))
        pick = lambda name: name if name in fams else "Segoe UI"
        self.f_label = tkfont.Font(family=pick("Noto Sans Medium"), size=-14)        # 14px, 500
        self.f_key = tkfont.Font(family=pick("Noto Sans Medium"), size=-11)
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
        self.kind = "off"                      # what the compact pill shows
        self.label = ""
        self.last = None                       # (src, said, dst, heard, seconds)
        self.levels = collections.deque([0.0] * 4, maxlen=4)
        self.speech = (0.0, 0.0)               # (start, end) of the translation playing, monotonic time
        self.hover = False

        self.size = (COMPACT_H, COMPACT_H)
        self.anim = None                       # (from_size, to_size, start, duration)
        self.settled_at = 0.0
        self._job = None
        self._sig = None
        self._chip = None                      # clickable swap chip, in canvas coordinates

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
        if event == "speaking":
            self.speech = data
            if self.mode == "compact" and self.kind in ("idle", "thinking"):
                self._compact("speaking", "Speaking")
            self._later_speech_end()
            return
        if event == "loading":
            self._compact("loading", "Starting")
        elif event in ("on", "idle"):
            if self._speaking():
                self._compact("speaking", "Speaking")
            else:
                self._compact("idle", pair_label(config.I_SPEAK, config.THEY_HEAR))
        elif event == "languages":
            self.v_speak.set(config.I_SPEAK)
            self.v_hear.set(config.THEY_HEAR)
            if self.mode == "compact" and self.kind == "idle":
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
            self.speech = (0.0, 0.0)
            self._compact("off", "Off")

    def _speaking(self):
        start, end = self.speech
        return start <= time.monotonic() < end

    def _later_speech_end(self):
        # when the translation finishes playing, put the pair label back
        ms = int(max(0.0, self.speech[1] - time.monotonic()) * 1000) + 50
        self.root.after(ms, lambda: self._handle("idle", None)
                        if self.kind == "speaking" and not self._speaking() else None)

    def _compact_width(self, kind, label):
        w = PAD_X + 14 + GAP + self.f_label.measure(label) + PAD_X
        if kind == "off" and self.keys:
            w += GAP + self._keycaps_width()
        if self.hover and kind == "idle" and self.on_swap:
            w += GAP + self._chip_width()
        return max(96, round(w / 4) * 4)       # snap to the 4px grid

    def _compact(self, kind, label):
        self._cancel()
        self.mode, self.kind, self.label = "compact", kind, label
        self._resize((self._compact_width(kind, label), COMPACT_H))

    def _expand(self, auto_collapse):
        if not self.last or not config.ISLAND_SHOW_TEXT:
            self._handle("idle", None)
            return
        self._cancel()
        self.mode = "expanded"
        self._resize((EXPANDED_W, EXPANDED_H))
        if auto_collapse:
            self._later(lambda: self._handle("idle", None), int(config.ISLAND_RESULT_SECONDS * 1000))

    def _resize(self, target, duration=RESIZE_MS):
        if not self.visible:
            self.visible = True
            self.size = (COMPACT_H, COMPACT_H)   # grows out of a small circle
            x = (self.root.winfo_screenwidth() - WIN_W) // 2
            self.root.geometry(f"{WIN_W}x{WIN_H}+{x}+0")   # placed once; never resized again
            self.root.deiconify()
            self.root.attributes("-topmost", True)
        if target != self.size:
            self.anim = (self.size, target, time.monotonic(), duration / 1000)
        else:
            self.settled_at = time.monotonic()
        self._sig = None

    def _later(self, fn, ms):
        self._job = self.root.after(ms, fn)

    def _cancel(self):
        if self._job:
            self.root.after_cancel(self._job)
            self._job = None

    # ── mouse ──
    def _pill_box(self):
        w, h = self.size
        x0 = (WIN_W - w) // 2
        return x0, TOP, x0 + w, TOP + h

    def _inside(self, e, box):
        x0, y0, x1, y1 = box
        return x0 <= e.x <= x1 and y0 <= e.y <= y1

    def _motion(self, e):
        self._set_hover(self._inside(e, self._pill_box()))

    def _set_hover(self, on):
        if on == self.hover:
            return
        self.hover = on
        if self.mode == "compact" and self.kind == "idle" and self.on_swap:
            self._resize((self._compact_width(self.kind, self.label), COMPACT_H), duration=240)

    def _click(self, e):
        if self._chip and self._inside(e, self._chip):
            self.on_swap()
            return
        if self.mode == "expanded":
            self._handle("idle", None)       # first click closes an open translation
        elif self.on_toggle:
            self.on_toggle()

    def _menu(self, e):
        m = tk.Menu(self.root, tearoff=0)
        is_on = self.kind not in ("off", "error")
        if self.on_toggle:
            m.add_command(label="Turn off" if is_on else "Turn on", accelerator="+".join(self.keys),
                          command=self.on_toggle)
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
            if self.on_swap:
                m.add_command(label="Swap languages", command=self.on_swap)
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

        busy = False
        if self.visible:
            now = time.monotonic()
            if self.anim:
                busy = True
                (w0, h0), (w1, h1), start, dur = self.anim
                p = ease((now - start) / dur)
                self.size = (round(w0 + (w1 - w0) * p), round(h0 + (h1 - h0) * p))
                if p >= 1:
                    self.anim = None
                    self.settled_at = now
                    if self.mode == "hiding":
                        self.visible = False
                        self.root.withdraw()
            if self.visible:
                fade = 0.0 if self.anim else min(1.0, (now - self.settled_at) / (FADE_MS / 1000))
                busy = busy or fade < 1 or self.kind == "listening" or self._speaking()
                self._draw(fade)
        self.root.after(FRAME_MS if busy else IDLE_MS, self._loop)

    def _draw(self, fade):
        w, h = self.size
        x0 = (WIN_W - w) // 2
        # radius follows the height: a circle-ended pill when compact, softer corners when expanded
        t = 0 if h <= COMPACT_H else min(1.0, (h - COMPACT_H) / (EXPANDED_H - COMPACT_H))
        self.pill.place(x0, TOP, w, h, COMPACT_R + (EXPANDED_R - COMPACT_R) * t)

        progress = None
        if self._speaking():
            s, e = self.speech
            progress = round((time.monotonic() - s) / max(0.01, e - s), 2)
        levels = tuple(round(x, 2) for x in self.levels) if self.kind == "listening" else ()
        sig = (w, h, round(fade, 2), self.mode, self.kind, self.label, self.last, levels, progress,
               self.hover)
        if sig == self._sig:
            return            # nothing visible changed: no redraw
        self._sig = sig

        c = self.canvas
        c.delete("content")
        self._chip = None
        if self.anim or self.mode == "hiding":
            return            # content appears once the shape has stopped moving
        ink = lambda color: mix(SURFACE, color, fade)
        text = lambda *a, **k: c.create_text(*a, tags="content", **k)

        if self.mode == "compact":
            cy = TOP + h // 2
            lx = x0 + PAD_X
            r = 4 + round(self.levels[-1] * 3) if self.kind == "listening" else 4
            dx = lx + 7
            c.create_oval(dx - r, cy - r, dx + r, cy + r, fill=ink(DOT.get(self.kind, MUTED)), outline="",
                          tags="content")
            tx = lx + 14 + GAP
            color = PRIMARY if self.kind in ("idle", "listening", "speaking", "error") else SECONDARY
            text(tx, cy, text=self.label, fill=ink(color), font=self.f_label, anchor="w")
            end_x = tx + self.f_label.measure(self.label)
            if self.kind == "off" and self.keys:
                self._keycaps(end_x + GAP, cy, fade)
            if self.kind == "idle" and self.hover and self.on_swap:
                self._swap_chip(end_x + GAP, cy, fade)
        else:
            src, said, dst, heard = self.last[:4]
            seconds = self.last[4] if len(self.last) > 4 else None
            # each line sits on its own script's side: right for Arabic and Hebrew, left for English.
            # The mark (and the timing under it) takes the other side, so it never collides with the text
            rtl = LANGS[dst]["rtl"]
            mx = x0 + (EXPANDED_PAD if rtl else w - EXPANDED_PAD - 28)
            self._mark(mx, TOP + 28, ink(MUTED), src, dst)
            if seconds is not None:
                text(mx + (0 if rtl else 28), TOP + 60, text=f"{seconds:.1f} s", fill=ink(MUTED), font=self.f_key,
                     anchor="w" if rtl else "e")
            for y, lang, line, font, color, n in ((28, src, said, self.f_said, SECONDARY, 64),
                                                  (60, dst, heard, self.f_heard, PRIMARY, 44)):
                right_side = LANGS[lang]["rtl"]
                x = x0 + (w - EXPANDED_PAD if right_side else EXPANDED_PAD)
                if not right_side and lang == src and rtl:
                    x = x0 + EXPANDED_PAD + 28 + GAP * 2      # English source next to the mark, not on it
                if right_side and not rtl and lang == src:
                    x = x0 + w - EXPANDED_PAD - 28 - GAP * 2
                if lang == dst and seconds is not None and not right_side:
                    x = x0 + EXPANDED_PAD                    # (mark and timing sit on the right)
                text(x, TOP + y, text=shorten(line, n), fill=ink(color), font=font[lang],
                     anchor="e" if right_side else "w")

        if progress is not None:
            # playback progress: a thin line along the bottom edge of the pill
            inset = 18 if self.mode == "compact" else EXPANDED_R
            y = TOP + h - 4
            x_start, x_end = x0 + inset, x0 + w - inset
            c.create_line(x_start, y, x_end, y, fill=ink(HAIRLINE), width=2, capstyle="round", tags="content")
            c.create_line(x_start, y, x_start + (x_end - x_start) * min(1.0, progress), y, fill=ink(GREEN),
                          width=2, capstyle="round", tags="content")

    def _mark(self, x, cy, color, src, dst):
        """The signature: the two languages' letters joined by a hairline, e.g. א—ع.
        It reads in the direction of the language being produced (see languages.mark_order)."""
        c = self.canvas
        left, right = mark_order(src, dst)
        lang_of = {LANGS[k]["mark"]: k for k in LANGS}
        c.create_text(x + 4, cy, text=left, fill=color, font=self.f_mark[lang_of[left]], anchor="center",
                      tags="content")
        c.create_line(x + 10, cy, x + 18, cy, fill=color, width=1, tags="content")
        c.create_text(x + 24, cy, text=right, fill=color, font=self.f_mark[lang_of[right]], anchor="center",
                      tags="content")

    def _keycaps_width(self):
        return sum(self.f_key.measure(k) + 12 for k in self.keys) + 4 * (len(self.keys) - 1)

    def _keycaps(self, x, cy, fade):
        """The hotkey as small keycaps, so people learn it from the pill itself."""
        for k in self.keys:
            w = self.f_key.measure(k) + 12
            self._chip_box(x, cy, w, fade)
            self.canvas.create_text(x + w / 2, cy, text=k, fill=mix(SURFACE, MUTED, fade), font=self.f_key,
                                    tags="content")
            x += w + 4

    def _chip_width(self):
        return self.f_key.measure("Swap") + 16

    def _swap_chip(self, x, cy, fade):
        """Shown on hover: flips the direction (who speaks which language) in one click."""
        w = self._chip_width()
        self._chip_box(x, cy, w, fade)
        self.canvas.create_text(x + w / 2, cy, text="Swap", fill=mix(SURFACE, PRIMARY, fade), font=self.f_key,
                                tags="content")
        self._chip = (x, cy - 10, x + w, cy + 10)

    def _chip_box(self, x, cy, w, fade):
        r = 5
        x1, y0, y1 = x + w, cy - 10, cy + 10
        pts = [x + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1,
               x1 - r, y1, x + r, y1, x, y1, x, y1 - r, x, y0 + r, x, y0]
        self.canvas.create_polygon(pts, smooth=True, fill=mix(SURFACE, RAISED, fade),
                                   outline=mix(SURFACE, HAIRLINE, fade), tags="content")
