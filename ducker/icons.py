"""The logo: a round, chubby little duck listening to music, drawn as a sticker (thick dark
outline, white border). The duck shows the state:

    watching  big headphones, eyes happily closed (music playing normally)
    lowered   earbuds in, eyes open (music turned down for other sound)
    paused    nothing on its ears, eyes open (music paused)
    off       asleep, a little faded, with a "z"
Drawn with Pillow at runtime, so there are no image files to ship.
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
INK = (28, 30, 40)
STICKER = (255, 255, 255)
DUCK = (255, 205, 40)
DUCK_LIGHT = (255, 226, 110)
BILL = (255, 128, 32)
BILL_DARK = (222, 92, 16)
BLUSH = (255, 140, 120)
GEAR = (52, 60, 82)
BUD = (250, 250, 250)
OFF_TINT = 0.55

S = 512        # drawing size; shrunk at the end for smooth edges
LINE = 14      # outline thickness
BORDER = 18    # white sticker border beyond the outline


def _dim(c, keep):
    grey = int(0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2])
    return tuple(int(grey + (v - grey) * keep) for v in c[:3])


def _grow(mask, px):
    """Widen a shape by about px pixels (a fast stand-in for a max filter)."""
    if px <= 0:
        return mask
    return mask.filter(ImageFilter.BoxBlur(px)).point(lambda v: 255 if v > 6 else v * 42)


class _Sticker:
    """Paints outlined shapes and remembers the overall outline for the white border."""

    def __init__(self):
        self.img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        self.silhouette = Image.new("L", (S, S), 0)

    def shape(self, draw_fn, color, line=LINE):
        m = Image.new("L", (S, S), 0)
        draw_fn(ImageDraw.Draw(m))
        outer = _grow(m, line)
        self.img.paste(INK + (255,), (0, 0), outer)
        self.img.paste(color + (255,), (0, 0), m)
        self.silhouette = ImageChops.lighter(self.silhouette, outer)
        return m

    def finish(self):
        out = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        out.paste(STICKER + (255,), (0, 0), _grow(self.silhouette, BORDER))
        out.alpha_composite(self.img)
        return out


def make_icon(state: str = WATCHING, size: int = 64) -> Image.Image:
    return _make_icon(state, size).copy()


@lru_cache(maxsize=32)
def _make_icon(state: str, size: int) -> Image.Image:
    if state not in ACCENT:
        state = WATCHING
    col = (lambda c: _dim(c, OFF_TINT)) if state == OFF else (lambda c: c)
    accent = ACCENT[state]
    st = _Sticker()
    ink = INK + (255,)

    # Feet peeking out at the bottom
    for x in (128, 314):
        st.shape(lambda d, x=x: d.ellipse((x, 404, x + 76, 466), fill=255), col(BILL))

    # Body: a round head melting into a chubby bottom, with a little tuft on top
    def body(d):
        d.ellipse((112, 70, 400, 330), fill=255)
        d.ellipse((76, 176, 436, 440), fill=255)
        d.ellipse((236, 44, 282, 100), fill=255)
    st.shape(body, col(DUCK))
    d = ImageDraw.Draw(st.img)
    d.ellipse((150, 120, 250, 170), fill=col(DUCK_LIGHT) + (255,))          # shine on the head
    d.arc((290, 272, 390, 372), 20, 120, fill=ink, width=11)                 # wing

    # Face
    ey, ex = 214, 86
    cx = 256
    for sx in (-1, 1):
        x = cx + sx * ex
        d.ellipse((x - 26, ey + 30, x + 26, ey + 56), fill=col(BLUSH) + (255,))   # blush
        if state in (WATCHING, OFF):     # closed, contented / sleepy
            d.arc((x - 30, ey - 34, x + 30, ey + 16), 25, 155, fill=ink, width=12)
        else:                            # open, with a glint
            d.ellipse((x - 20, ey - 26, x + 20, ey + 18), fill=ink)
            d.ellipse((x - 10, ey - 18, x + 2, ey - 6), fill=(255, 255, 255, 255))
    # Bill: flat oval with a smile line
    d.rounded_rectangle((cx - 62 - 10, ey + 6, cx + 62 + 10, ey + 72), radius=34, fill=ink)
    d.rounded_rectangle((cx - 62, ey + 16, cx + 62, ey + 62), radius=24, fill=col(BILL) + (255,))
    d.rounded_rectangle((cx - 62, ey + 42, cx + 62, ey + 62), radius=12, fill=col(BILL_DARK) + (255,))
    d.arc((cx - 50, ey + 10, cx + 50, ey + 46), 20, 160, fill=ink, width=8)

    if state == WATCHING:     # headphones: band over the head, cups on both sides
        st.shape(lambda d: d.arc((70, 40, 442, 330), 195, 345, fill=255, width=30), GEAR, line=10)
        for x in (88, 424):
            st.shape(lambda d, x=x: d.rounded_rectangle((x - 44, 160, x + 44, 290), radius=40, fill=255), GEAR)
            d = ImageDraw.Draw(st.img)
            d.rounded_rectangle((x - 26, 178, x + 26, 272), radius=26, fill=accent + (255,))
    elif state == LOWERED:    # earbuds with stems
        for sx in (-1, 1):
            x = cx + sx * 160
            st.shape(lambda d, x=x, sx=sx: (d.ellipse((x - 40, 136, x + 40, 216), fill=255),
                                           d.rounded_rectangle((x + sx * 8 - 16, 180, x + sx * 8 + 16, 276), radius=16, fill=255)),
                     BUD, line=11)
            d = ImageDraw.Draw(st.img)
            d.ellipse((x - 22, 154, x + 22, 198), fill=accent + (255,))
    elif state == OFF:        # a "z" floating up
        st.shape(lambda d: d.line([(352, 40), (432, 40), (352, 120), (432, 120)], fill=255, width=26, joint="curve"),
                 (226, 232, 240), line=10)

    return st.finish().resize((size, size), Image.LANCZOS)


def save_ico(path: str) -> None:
    big = make_icon(WATCHING, 256)
    big.save(path, sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
