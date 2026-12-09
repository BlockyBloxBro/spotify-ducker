"""The logo: a soft, round little duck listening to music, drawn as a hand-made sticker (wobbly
dark outline, white border) and turned three-quarters to the left. The duck shows the state:

    watching  big headphones, eyes happily closed (music playing normally)
    lowered   earbuds in, eyes open (music turned down for other sound)
    paused    nothing on its ears, eyes open (music paused)
    off       asleep, a little faded, with a "z"
Every shape is a smooth spline drawn large and shrunk, so there are no image files to ship.
"""
from __future__ import annotations

from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFilter

WATCHING, LOWERED, PAUSED, OFF = "watching", "lowered", "paused", "off"

ACCENT = {
    WATCHING: (45, 212, 191),   # teal
    LOWERED: (251, 191, 36),    # amber
    PAUSED: (96, 165, 250),     # blue
    OFF: (148, 163, 184),       # grey
}
INK = (30, 30, 42)
STICKER = (255, 255, 255)
DUCK = (255, 202, 40)
DUCK_SHADE = (240, 168, 20)
DUCK_LIGHT = (255, 228, 120)
BILL = (255, 124, 34)
BILL_DARK = (216, 84, 18)
BLUSH = (255, 138, 118)
GEAR = (58, 66, 92)
GEAR_LIGHT = (104, 116, 150)
BUD = (250, 250, 250)
OFF_TINT = 0.55

K = 2           # design units are 0-512; drawn at 2x for smooth edges
S = 512 * K
LINE = 13       # outline thickness, design units
BORDER = 16     # white sticker border beyond the outline
FIT, SHIFT = 0.86, (36, 40)   # shrink the design so the border fits inside the icon


def _p(x, y):
    return ((x * FIT + SHIFT[0]) * K, (y * FIT + SHIFT[1]) * K)


def _dim(c, keep):
    grey = int(0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2])
    return tuple(int(grey + (v - grey) * keep) for v in c[:3])


def _spline(points, closed=True, steps=14):
    """Catmull-Rom curve through the points, scaled to the drawing size."""
    pts = [_p(x, y) for x, y in points]
    n = len(pts)
    out = []
    segs = n if closed else n - 1
    for i in range(segs):
        p0 = pts[(i - 1) % n] if closed else pts[max(i - 1, 0)]
        p1, p2 = pts[i], pts[(i + 1) % n]
        p3 = pts[(i + 2) % n] if closed else pts[min(i + 2, n - 1)]
        for s in range(steps):
            t = s / steps
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * (2 * p1[j] + (-p0[j] + p2[j]) * t + (2 * p0[j] - 5 * p1[j] + 4 * p2[j] - p3[j]) * t2
                                    + (-p0[j] + 3 * p1[j] - 3 * p2[j] + p3[j]) * t3) for j in range(2)))
    if not closed:
        out.append(pts[-1])
    return out


def _grow(mask, px):
    if px <= 0:
        return mask
    return mask.filter(ImageFilter.BoxBlur(px)).point(lambda v: 255 if v > 6 else v * 42)


class _Sticker:
    def __init__(self):
        self.img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        self.silhouette = Image.new("L", (S, S), 0)

    def blob(self, points, color, line=LINE):
        m = Image.new("L", (S, S), 0)
        ImageDraw.Draw(m).polygon(_spline(points), fill=255)
        return self.fill(m, color, line)

    def fill(self, m, color, line=LINE):
        # A hand-inked outline: heavier on the lower right, lighter on the upper left
        outer = ImageChops.lighter(_grow(m, int(line * K * 0.8)),
                                   ImageChops.offset(_grow(m, int(line * K)), int(3 * K), int(4 * K)))
        self.img.paste(INK + (255,), (0, 0), outer)
        self.img.paste(color + (255,), (0, 0), m)
        self.silhouette = ImageChops.lighter(self.silhouette, outer)
        return m

    def stroke(self, points, color, width, closed=False):
        d = ImageDraw.Draw(self.img)
        pts = _spline(points, closed=closed)
        w = int(width * K)
        d.line(pts, fill=color + (255,), width=w, joint="curve")
        for p in (pts[0], pts[-1]):
            d.ellipse((p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2), fill=color + (255,))

    def thick(self, points, color, width, line=LINE):
        """A stroked band with its own outline (headphone band, the z)."""
        m = Image.new("L", (S, S), 0)
        d = ImageDraw.Draw(m)
        pts = _spline(points, closed=False)
        w = int(width * K)
        d.line(pts, fill=255, width=w, joint="curve")
        for p in (pts[0], pts[-1]):
            d.ellipse((p[0] - w / 2, p[1] - w / 2, p[0] + w / 2, p[1] + w / 2), fill=255)
        return self.fill(m, color, line)

    def oval(self, box, color):
        ImageDraw.Draw(self.img).ellipse(_p(*box[:2]) + _p(*box[2:]), fill=color + (255,))

    def tint(self, points, color, clip):
        m = Image.new("L", (S, S), 0)
        ImageDraw.Draw(m).polygon(_spline(points), fill=255)
        self.img.paste(color + (255,), (0, 0), ImageChops.multiply(m, clip))

    def fuzz(self, mask):
        noise = Image.effect_noise((S, S), 40).filter(ImageFilter.GaussianBlur(1.2))
        for base, sign in (((0, 0, 0), -1), ((255, 255, 255), 1)):
            layer = Image.new("RGBA", (S, S), base + (0,))
            layer.putalpha(ImageChops.multiply(noise.point(lambda v: max(0, sign * (v - 128)) // 3), mask))
            self.img.alpha_composite(layer)

    def finish(self):
        out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        out.paste(STICKER + (255,), (0, 0), _grow(self.silhouette, BORDER * K))
        out.alpha_composite(self.img)
        return out


BODY = [(236, 66), (300, 62), (362, 96), (410, 158), (436, 236), (446, 316), (430, 390), (384, 440),
        (310, 462), (226, 464), (148, 448), (92, 404), (66, 334), (68, 252), (92, 176), (140, 110), (184, 78)]
TUFT = [(206, 78), (214, 40), (236, 30), (232, 58), (256, 44), (262, 70), (240, 92)]
SHADE = [(446, 300), (436, 380), (384, 440), (300, 466), (200, 462), (130, 440), (210, 430), (330, 410), (410, 360)]


def _foot(x, y, flip=1):
    f = flip
    return [(x, y - 22), (x + 34 * f, y - 18), (x + 58 * f, y - 2), (x + 62 * f, y + 18), (x + 44 * f, y + 30),
            (x + 26 * f, y + 24), (x + 12 * f, y + 36), (x - 8 * f, y + 30), (x - 20 * f, y + 36), (x - 32 * f, y + 22),
            (x - 30 * f, y)]


@lru_cache(maxsize=32)
def _make_icon(state: str, size: int) -> Image.Image:
    if state not in ACCENT:
        state = WATCHING
    col = (lambda c: _dim(c, OFF_TINT)) if state == OFF else (lambda c: c)
    accent = ACCENT[state]
    st = _Sticker()

    # Far-side headphone cup / earbud, peeking out behind the head
    if state == WATCHING:
        st.blob([(70, 170), (92, 160), (104, 200), (102, 262), (84, 286), (60, 276), (50, 226), (54, 186)], GEAR)
    elif state == LOWERED:
        st.blob([(70, 186), (90, 178), (98, 200), (92, 222), (72, 226), (62, 206)], BUD, line=10)

    # Body, tuft and feet
    st.blob(TUFT, col(DUCK))
    body = st.blob(BODY, col(DUCK))
    st.tint(SHADE, col(DUCK_SHADE), body)
    st.tint([(132, 120), (176, 92), (214, 96), (190, 124), (150, 148)], col(DUCK_LIGHT), body)
    st.fuzz(body)
    st.stroke([(344, 372), (376, 398), (410, 390), (424, 360)], INK, 9)            # wing
    st.blob(_foot(132, 436, -1), col(BILL))
    st.blob(_foot(262, 452, 1), col(BILL))
    for x, y, f in ((132, 436, -1), (262, 452, 1)):
        for t in (12, 30):
            st.stroke([(x + t * f, y + 8), (x + (t + 4) * f, y + 28)], INK, 6)

    # Face, turned to the left
    st.oval((272, 252, 330, 282), col(BLUSH))
    st.oval((86, 254, 116, 276), col(BLUSH))
    eyes = ((140, 206, 0.8), (246, 198, 1.0))       # far eye smaller
    for x, y, s in eyes:
        if state in (WATCHING, OFF):     # closed, content
            st.stroke([(x - 22 * s, y - 6), (x, y + 8 * s), (x + 22 * s, y - 4)], INK, 10)
        else:                            # open, with a glint
            st.oval((x - 15 * s, y - 24 * s, x + 15 * s, y + 18 * s), INK)
            st.oval((x - 8 * s, y - 17 * s, x + 2 * s, y - 7 * s), (255, 255, 255))
    bill = [(132, 238), (176, 226), (224, 230), (250, 246), (242, 270), (204, 284), (158, 282), (126, 266)]
    st.blob(bill, col(BILL), line=9)
    st.tint([(126, 262), (160, 266), (204, 268), (246, 258), (242, 270), (204, 286), (158, 284)], col(BILL_DARK),
            Image.new("L", (S, S), 255))
    st.stroke([(150, 248), (190, 258), (230, 248)], INK, 6)                     # content smile

    if state == WATCHING:     # chunky over-ear headphones wrapping the head
        st.thick([(76, 196), (96, 118), (160, 62), (250, 40), (334, 56), (392, 108), (414, 176)], GEAR, 40, line=10)
        st.stroke([(110, 128), (168, 76), (250, 56), (326, 70)], GEAR_LIGHT, 9)
        st.blob([(360, 158), (410, 142), (450, 166), (464, 230), (452, 296), (412, 320), (368, 304), (350, 236)], GEAR)
        st.blob([(376, 178), (416, 166), (440, 196), (444, 246), (428, 290), (396, 298), (374, 270), (368, 220)], accent,
                line=0)
        st.stroke([(394, 196), (390, 222), (392, 246)], (255, 255, 255), 8)
    elif state == LOWERED:    # earbud with its stem
        st.blob([(372, 170), (402, 160), (426, 178), (430, 206), (418, 230), (420, 290), (404, 300), (392, 240),
                 (374, 222), (362, 196)], BUD, line=10)
        st.oval((380, 176, 414, 210), accent)
    elif state == OFF:        # a "z" floating up
        st.thick([(352, 34), (430, 30), (350, 108), (432, 104)], (226, 232, 240), 22, line=9)

    return st.finish().resize((size, size), Image.LANCZOS)


def make_icon(state: str = WATCHING, size: int = 64) -> Image.Image:
    return _make_icon(state, size).copy()


def save_ico(path: str) -> None:
    big = make_icon(WATCHING, 256)
    big.save(path, sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
