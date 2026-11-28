"""
Renders the README images from the app's own fonts, colors and sizes:
    docs/banner.png   1280x640 header (also the repo's social preview)
    docs/pipeline.png the how-it-works diagram
    docs/demo.gif     the island going through two real translations

    python docs/render.py      (needs Pillow built with raqm for Arabic/Hebrew shaping)
"""
import os
import sys

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from languages import LANGS, mark_order  # noqa: E402

FONTS = os.path.join(ROOT, "fonts")
F_LATIN = os.path.join(FONTS, "NotoSans-Medium.ttf")
F_AR = os.path.join(FONTS, "BridgeArabic-Regular.ttf")
F_HE = os.path.join(FONTS, "BridgeHebrew-Medium.ttf")
FAMILY = {"ar": F_AR, "he": F_HE, "en": F_LATIN}

# same tokens as island.py
SURFACE, HAIRLINE, RAISED = "#0f0f10", "#202021", "#232325"
PRIMARY, SECONDARY, MUTED = "#ededed", "#a1a1a6", "#85858b"
GREEN, AMBER = "#4cc38a", "#e0a03a"
DOT = {"off": MUTED, "loading": AMBER, "idle": GREEN, "listening": GREEN, "thinking": AMBER}
PAGE = "#141415"          # graphite page background around the island


def font(path, px):
    return ImageFont.truetype(path, round(px))


def ease(t):
    """cubic-bezier(0.22, 1, 0.36, 1), same curve as the island."""
    if t <= 0:
        return 0.0
    if t >= 1:
        return 1.0
    p1x, p1y, p2x, p2y = 0.22, 1, 0.36, 1
    s = lambda a1, a2, x: ((1 - 3 * a2 + 3 * a1) * x + (3 * a2 - 6 * a1)) * x * x + 3 * a1 * x
    x = t
    for _ in range(8):
        d = (3 * (1 - 3 * p2x + 3 * p1x)) * x * x + 2 * (3 * p2x - 6 * p1x) * x + 3 * p1x
        dx = s(p1x, p2x, x) - t
        if abs(dx) < 1e-4 or d == 0:
            break
        x -= dx / d
    return s(p1y, p2y, min(max(x, 0), 1))


def mix(c1, c2, a):
    h = lambda c: [int(c[i:i + 2], 16) for i in (1, 3, 5)]
    return tuple(round(x + (y - x) * a) for x, y in zip(h(c1), h(c2)))


class Painter:
    """Draws the island at scale S (2 = retina-sharp, then shrunk)."""

    def __init__(self, s=2):
        self.s = s
        self.f_label = font(F_LATIN, 14 * s)
        self.f_key = font(F_LATIN, 11 * s)
        self.f_said = {k: font(v, 15 * s) for k, v in FAMILY.items()}
        self.f_heard = {k: font(v, (17 if k == "en" else 18) * s) for k, v in FAMILY.items()}
        self.f_mark = {"ar": font(F_AR, 14 * s), "he": font(F_HE, 13 * s), "en": font(F_LATIN, 12 * s)}

    def pill(self, img, cx, top, w, h, radius):
        s = self.s
        d = ImageDraw.Draw(img)
        x0 = cx - w * s // 2
        r = min(radius, h // 2) * s
        d.rounded_rectangle((x0, top, x0 + w * s, top + h * s), radius=r, fill=HAIRLINE)
        d.rounded_rectangle((x0 + s, top + s, x0 + w * s - s, top + h * s - s), radius=r - s, fill=SURFACE)
        return x0

    def compact_width(self, label, keys=None):
        w = 16 + 14 + 8 + self.f_label.getlength(label) / self.s + 16
        if keys:
            w += 8 + sum(self.f_key.getlength(k) / self.s + 12 for k in keys) + 4 * (len(keys) - 1)
        return max(96, round(w / 4) * 4)

    def compact(self, img, cx, top, w, kind, label, fade=1.0, r=4, keys=None, pressed=False):
        s = self.s
        x0 = self.pill(img, cx, top, w, 36, 18)
        if fade <= 0:
            return
        d = ImageDraw.Draw(img)
        cy = top + 18 * s
        dx = x0 + 23 * s
        d.ellipse((dx - r * s, cy - r * s, dx + r * s, cy + r * s), fill=mix(SURFACE, DOT[kind], fade))
        color = PRIMARY if kind in ("idle", "listening") else SECONDARY
        d.text((x0 + 38 * s, cy), label, font=self.f_label, fill=mix(SURFACE, color, fade), anchor="lm")
        if keys:
            x = x0 + (38 + 8) * s + self.f_label.getlength(label)
            for k in keys:
                kw = self.f_key.getlength(k) / s + 12
                fill = mix(SURFACE, "#3a3a3d" if pressed else RAISED, fade)
                d.rounded_rectangle((x, cy - 10 * s, x + kw * s, cy + 10 * s), radius=5 * s, fill=fill,
                                    outline=mix(SURFACE, HAIRLINE, fade), width=max(1, round(s)))
                d.text((x + kw * s / 2, cy), k, font=self.f_key,
                       fill=mix(SURFACE, PRIMARY if pressed else MUTED, fade), anchor="mm")
                x += (kw + 4) * s

    def mark(self, d, x, cy, color, src, dst):
        s = self.s
        lang_of = {LANGS[k]["mark"]: k for k in LANGS}
        a, b = mark_order(src, dst)
        d.text((x + 4 * s, cy), a, font=self.f_mark[lang_of[a]], fill=color, anchor="mm")
        d.line((x + 10 * s, cy, x + 18 * s, cy), fill=color, width=max(1, round(s)))
        d.text((x + 24 * s, cy), b, font=self.f_mark[lang_of[b]], fill=color, anchor="mm")

    def expanded(self, img, cx, top, w, h, src, said, dst, heard, fade=1.0):
        s = self.s
        x0 = self.pill(img, cx, top, w, h, 24)
        if fade <= 0 or w < 544 or h < 88:
            return
        d = ImageDraw.Draw(img)
        rtl = LANGS[dst]["rtl"]
        self.mark(d, x0 + (20 if rtl else w - 48) * s, top + 28 * s, mix(SURFACE, MUTED, fade), src, dst)
        for y, lang, text, f, color in ((28, src, said, self.f_said, SECONDARY), (60, dst, heard, self.f_heard, PRIMARY)):
            right = LANGS[lang]["rtl"]
            x = w - 20 if right else 20
            if not right and lang == src and rtl:
                x = 20 + 28 + 16
            if right and not rtl and lang == src:
                x = w - 20 - 28 - 16
            kw = dict(direction="rtl", language=lang) if right else {}
            d.text((x0 + x * s, top + y * s), text, font=f[lang], fill=mix(SURFACE, color, fade),
                   anchor="rm" if right else "lm", **kw)


# ── banner ────────────────────────────────────────────────────────────
def banner(path):
    W, H, s = 1280, 640, 2
    img = Image.new("RGB", (W * s, H * s), PAGE)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W * s - 1, H * s - 1), outline=HAIRLINE, width=2 * s)

    # left: what it is, in plain words
    big, sub, meta = font(F_LATIN, 96 * s), font(F_LATIN, 32 * s), font(F_LATIN, 20 * s)
    x = 80 * s
    d.text((x, 214 * s), "Bridge", font=big, fill=PRIMARY, anchor="ls")
    d.text((x, 284 * s), "Speak your language", font=sub, fill=PRIMARY, anchor="ls")
    d.text((x, 326 * s), "in any call.", font=sub, fill=PRIMARY, anchor="ls")
    d.text((x, 368 * s), "They hear theirs.", font=sub, fill=SECONDARY, anchor="ls")
    d.text((x, 440 * s), "Arabic, Hebrew and English", font=meta, fill=MUTED, anchor="ls")
    d.text((x, 470 * s), "Zoom, WhatsApp, Teams, Meet", font=meta, fill=MUTED, anchor="ls")
    d.text((x, 500 * s), "Runs on your own PC", font=meta, fill=MUTED, anchor="ls")

    # right: the product at 1.25x, so it still reads when GitHub shrinks the banner
    p = Painter(2.5)
    cx = round(872 * s)
    p.compact(img, cx, 170 * s, p.compact_width("Listening"), "listening", "Listening", r=6)
    p.expanded(img, cx, 240 * s, 544, 88, "ar", "وين صرت؟ أنا بستناك عند المدخل",
               "he", "איפה אתה? אני מחכה לך בכניסה")
    p.expanded(img, cx, 370 * s, 544, 88, "he", "אני אגיע בעוד עשר דקות",
               "en", "I'll be there in ten minutes")
    img.resize((W, H), Image.LANCZOS).save(path, optimize=True)


def pipeline(path):
    """The how-it-works diagram, readable at README width (mermaid's version gets squeezed)."""
    W, H, s = 1280, 300, 2
    img = Image.new("RGB", (W * s, H * s), PAGE)
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, W * s - 1, H * s - 1), outline=HAIRLINE, width=2 * s)
    title, sub, step = font(F_LATIN, 26 * s), font(F_LATIN, 18 * s), font(F_LATIN, 16 * s)
    steps = [
        ("You speak", "your real mic", None),
        ("Hear", "Whisper · GPU", "text + language"),
        ("Translate", "Gemma 3 4B · GPU", "into their language"),
        ("Speak", "Piper · CPU", "a natural voice"),
        ("They hear", "via VB-Cable", None),
    ]
    n, gap, top, bh = len(steps), 40, 78, 140
    bw = (W - 2 * 56 - gap * (n - 1)) / n
    for i, (t, sb, note) in enumerate(steps):
        x0 = 56 + i * (bw + gap)
        edge = i in (0, n - 1)
        d.rounded_rectangle((x0 * s, top * s, (x0 + bw) * s, (top + bh) * s), radius=16 * s,
                            fill=SURFACE if not edge else PAGE, outline=HAIRLINE if not edge else "#2c2c2f", width=2 * s)
        cx = (x0 + bw / 2) * s
        d.text((cx, (top + 58) * s), t, font=title, fill=PRIMARY, anchor="ms")
        d.text((cx, (top + 92) * s), sb, font=sub, fill=SECONDARY if not edge else MUTED, anchor="ms")
        if note:
            d.text((cx, (top + bh + 36) * s), note, font=step, fill=MUTED, anchor="ms")
        if i < n - 1:   # arrow to the next step
            ax0, ax1, ay = (x0 + bw + 8) * s, (x0 + bw + gap - 8) * s, (top + bh / 2) * s
            d.line((ax0, ay, ax1, ay), fill=MUTED, width=2 * s)
            d.polygon([(ax1, ay), (ax1 - 8 * s, ay - 6 * s), (ax1 - 8 * s, ay + 6 * s)], fill=MUTED)
    img.resize((W, H), Image.LANCZOS).save(path, optimize=True)


# ── animated demo ─────────────────────────────────────────────────────
def demo(path):
    W, H, s, FPS = 600, 136, 3, 20       # logical size; drawn at 3x, saved at 1.5x so it reads on GitHub
    OUT = (900, 204)
    p = Painter(s)
    cx, top = W * s // 2, 24 * s
    keys = ["Ctrl", "Alt", "B"]
    frames, durations = [], []

    def frame(draw_fn, ms):
        img = Image.new("RGB", (W * s, H * s), PAGE)
        draw_fn(img)
        frames.append(img.resize(OUT, Image.LANCZOS))
        durations.append(ms)

    def hold_compact(kind, label, ms, **kw):
        w = p.compact_width(label, kw.get("keys"))
        frame(lambda im: p.compact(im, cx, top, w, kind, label, **kw), ms)

    def morph_compact(kind_a, label_a, kind_b, label_b, n=6, keys_a=None):
        wa, wb = p.compact_width(label_a, keys_a), p.compact_width(label_b)
        for i in range(1, n + 1):
            t = ease(i / n)
            w = round(wa + (wb - wa) * t)
            frame(lambda im, w=w: p.compact(im, cx, top, w, kind_b, label_b, fade=0), 1000 // FPS)
        for i in range(1, 4):   # text fades in after the shape settles
            frame(lambda im, f=i / 3: p.compact(im, cx, top, wb, kind_b, label_b, fade=f), 1000 // FPS)

    def listen(label, levels):
        w = p.compact_width(label)
        for lv in levels:
            frame(lambda im, r=4 + round(lv * 3): p.compact(im, cx, top, w, "listening", label, r=r), 60)

    def expand(label, src, said, dst, heard, hold):
        wa, ha = p.compact_width(label), 36
        for i in range(1, 8):
            t = ease(i / 7)
            w, h = round(wa + (544 - wa) * t), round(ha + (88 - ha) * t)
            frame(lambda im, w=w, h=h: p.expanded(im, cx, top, w, h, src, said, dst, heard), 1000 // FPS)
        for i in range(1, 4):
            frame(lambda im, f=i / 3: p.expanded(im, cx, top, 544, 88, src, said, dst, heard, fade=f), 1000 // FPS)
        frame(lambda im: p.expanded(im, cx, top, 544, 88, src, said, dst, heard), hold)

    def collapse(label_to, kind_to):
        wb = p.compact_width(label_to)
        for i in range(1, 8):
            t = ease(i / 7)
            w, h = round(544 + (wb - 544) * t), round(88 + (36 - 88) * t)
            if h > 36:
                frame(lambda im, w=w, h=h: p.expanded(im, cx, top, w, h, "ar", "", "he", "", fade=0), 1000 // FPS)
            else:
                frame(lambda im, w=w: p.compact(im, cx, top, w, kind_to, label_to, fade=0), 1000 // FPS)
        for i in range(1, 4):
            frame(lambda im, f=i / 3: p.compact(im, cx, top, wb, kind_to, label_to, fade=f), 1000 // FPS)

    voice = [0.2, 0.55, 0.8, 0.6, 0.9, 0.7, 0.4, 0.75, 1.0, 0.65, 0.5, 0.85, 0.6, 0.3, 0.7, 0.9, 0.55, 0.35, 0.2, 0.1]

    hold_compact("off", "Off", 1400, keys=keys)
    hold_compact("off", "Off", 260, keys=keys, pressed=True)
    morph_compact("off", "Off", "loading", "Starting", keys_a=keys)
    hold_compact("loading", "Starting", 900)
    morph_compact("loading", "Starting", "idle", "Arabic to Hebrew")
    hold_compact("idle", "Arabic to Hebrew", 900)
    morph_compact("idle", "Arabic to Hebrew", "listening", "Listening")
    listen("Listening", voice)
    morph_compact("listening", "Listening", "thinking", "Translating")
    hold_compact("thinking", "Translating", 1100)
    expand("Translating", "ar", "وين صرت؟ أنا بستناك عند المدخل", "he", "איפה אתה? אני מחכה לך בכניסה", 2600)
    collapse("Arabic to Hebrew", "idle")
    hold_compact("idle", "Arabic to Hebrew", 500)
    # second sentence: switched to English mid-call from the menu
    morph_compact("idle", "Arabic to Hebrew", "idle", "Arabic to English")
    hold_compact("idle", "Arabic to English", 700)
    morph_compact("idle", "Arabic to English", "listening", "Listening")
    listen("Listening", voice[::-1])
    morph_compact("listening", "Listening", "thinking", "Translating")
    hold_compact("thinking", "Translating", 900)
    expand("Translating", "ar", "بوصل بعد عشر دقايق، خليك هناك", "en", "I'll be there in ten minutes, stay there", 2600)
    collapse("Arabic to English", "idle")
    hold_compact("idle", "Arabic to English", 1200)

    # one shared palette keeps the gif small and stops colors flickering between frames
    picks = frames[::8]
    sheet = Image.new("RGB", (OUT[0], OUT[1] * len(picks)))
    for i, f in enumerate(picks):
        sheet.paste(f, (0, OUT[1] * i))
    pal = sheet.quantize(colors=128, method=Image.Quantize.MEDIANCUT)
    q = [f.quantize(palette=pal, dither=Image.Dither.NONE) for f in frames]
    q[0].save(path, save_all=True, append_images=q[1:], duration=durations, loop=0, optimize=True, disposal=1)


if __name__ == "__main__":
    banner(os.path.join(HERE, "banner.png"))
    pipeline(os.path.join(HERE, "pipeline.png"))
    demo(os.path.join(HERE, "demo.gif"))
    print("rendered banner.png, pipeline.png and demo.gif")
