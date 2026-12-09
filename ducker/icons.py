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
GEAR_LIGHT = (92, 104, 134)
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

    def fuzz(self, mask):
        """A soft, felt-like grain over a filled area."""
        noise = Image.effect_noise((S, S), 40).filter(ImageFilter.GaussianBlur(0.8))
        shade = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        shade.putalpha(ImageChops.multiply(noise.point(lambda v: max(0, 128 - v) // 3), mask))
        light = Image.new("RGBA", (S, S), (255, 255, 255, 0))
        light.putalpha(ImageChops.multiply(noise.point(lambda v: max(0, v - 128) // 3), mask))
        self.img.alpha_composite(shade)
        self.img.alpha_composite(light)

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

    # Body: one soft, round blob, a touch wider at the bottom, with a little tuft
    def body(d):
        d.ellipse((74, 84, 438, 430), fill=255)
        d.ellipse((60, 190, 452, 452), fill=255)
        d.ellipse((232, 52, 276, 104), fill=255)
    body_mask = st.shape(body, col(DUCK))
    st.fuzz(body_mask)
    d = ImageDraw.Draw(st.img)
    d.ellipse((140, 118, 236, 160), fill=col(DUCK_LIGHT) + (255,))          # soft shine
    d.arc((322, 300, 412, 380), 15, 125, fill=ink, width=11)                 # wing

    # Feet sticking out in front, with toes
    for x in (130, 300):
        st.shape(lambda d, x=x: d.ellipse((x, 398, x + 84, 470), fill=255), col(BILL))
        d = ImageDraw.Draw(st.img)
        for t in (28, 56):
            d.line((x + t, 446, x + t, 470), fill=ink, width=8)

    # Face, set low and close together like a chick
    cx, ey, ex = 256, 236, 74
    for sx in (-1, 1):
        x = cx + sx * (ex + 40)
        d.ellipse((x - 26, ey + 22, x + 26, ey + 46), fill=col(BLUSH) + (255,))   # blush
        x = cx + sx * ex
        if state in (WATCHING, OFF):     # closed, content
            d.arc((x - 30, ey - 36, x + 30, ey + 10), 30, 150, fill=ink, width=12)
        else:                            # open, with a glint
            d.ellipse((x - 18, ey - 30, x + 18, ey + 10), fill=ink)
            d.ellipse((x - 9, ey - 22, x + 2, ey - 11), fill=(255, 255, 255, 255))
    # Bill: a flat oval with a content smile line
    d.ellipse((cx - 58, ey - 2, cx + 58, ey + 58), fill=ink)
    d.ellipse((cx - 48, ey + 8, cx + 48, ey + 48), fill=col(BILL) + (255,))
    d.chord((cx - 48, ey + 8, cx + 48, ey + 48), 20, 160, fill=col(BILL_DARK) + (255,))
    d.arc((cx - 36, ey + 2, cx + 36, ey + 34), 30, 150, fill=ink, width=7)

    if state == WATCHING:     # chunky over-ear headphones wrapping the head
        band = (52, 26, 460, 400)
        st.shape(lambda d: d.arc(band, 190, 350, fill=255, width=46), GEAR, line=11)
        d = ImageDraw.Draw(st.img)
        d.arc((band[0] + 12, band[1] + 12, band[2] - 12, band[3] - 12), 200, 340, fill=GEAR_LIGHT + (255,), width=10)
        for sx in (-1, 1):
            x = cx + sx * 182
            st.shape(lambda d, x=x: d.rounded_rectangle((x - 50, 150, x + 50, 312), radius=48, fill=255), GEAR)
            d = ImageDraw.Draw(st.img)
            d.rounded_rectangle((x - 32 + sx * 6, 170, x + 32 + sx * 6, 292), radius=32, fill=accent + (255,))
            d.rounded_rectangle((x - 14 + sx * 14, 190, x + 6 + sx * 14, 240), radius=10, fill=(255, 255, 255, 110))
    elif state == LOWERED:    # earbuds with stems
        for sx in (-1, 1):
            x = cx + sx * 168
            st.shape(lambda d, x=x, sx=sx: (d.ellipse((x - 40, 146, x + 40, 226), fill=255),
                                           d.rounded_rectangle((x + sx * 8 - 16, 190, x + sx * 8 + 16, 286), radius=16, fill=255)),
                     BUD, line=11)
            d = ImageDraw.Draw(st.img)
            d.ellipse((x - 22, 164, x + 22, 208), fill=accent + (255,))
    elif state == OFF:        # a "z" floating up
        st.shape(lambda d: d.line([(356, 30), (436, 30), (356, 110), (436, 110)], fill=255, width=26, joint="curve"),
                 (226, 232, 240), line=10)

    return st.finish().resize((size, size), Image.LANCZOS)


def save_ico(path: str) -> None:
    big = make_icon(WATCHING, 256)
    big.save(path, sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
