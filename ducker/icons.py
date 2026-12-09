"""The logo: a yellow duck listening to music, on a round navy badge. The duck shows the state:

    watching  big headphones, eyes happily closed (music playing normally)
    lowered   small earbuds, eyes open (music turned down for other sound)
    paused    nothing on its ears, eyes open (music paused)
    off       asleep, greyed out, with a "z"
The badge rim takes the state's colour too, so the tray icon reads at 16 px.
Drawn with Pillow at runtime, so there are no image files to ship.
"""
from __future__ import annotations

from PIL import Image, ImageDraw

WATCHING, LOWERED, PAUSED, OFF = "watching", "lowered", "paused", "off"

NAVY_TOP, NAVY_BOTTOM = (36, 46, 68), (18, 23, 36)
ACCENT = {
    WATCHING: (45, 212, 191),   # teal
    LOWERED: (251, 191, 36),    # amber
    PAUSED: (96, 165, 250),     # blue
    OFF: (120, 128, 140),       # grey
}
DUCK = (253, 216, 53)
DUCK_SHADE = (245, 180, 20)
BILL = (251, 133, 0)
BILL_SHADE = (214, 98, 0)
EYE = (24, 28, 38)
OFF_TINT = 0.55  # how much of the colour the sleeping duck keeps


def _vertical_gradient(size, top, bottom):
    g = Image.new("RGBA", (1, size[1]))
    for y in range(size[1]):
        t = y / max(1, size[1] - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,))
    return g.resize(size)


def _dim(c, keep):
    grey = int(0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2])
    return tuple(int(grey + (v - grey) * keep) for v in c[:3])


def make_icon(state: str = WATCHING, size: int = 64) -> Image.Image:
    S = 512  # draw big, then shrink for smooth edges
    if state not in ACCENT:
        state = WATCHING
    asleep = state == OFF
    duck, shade = (_dim(DUCK, OFF_TINT), _dim(DUCK_SHADE, OFF_TINT)) if asleep else (DUCK, DUCK_SHADE)
    bill, bill_shade = (_dim(BILL, OFF_TINT), _dim(BILL_SHADE, OFF_TINT)) if asleep else (BILL, BILL_SHADE)
    accent = ACCENT[state]

    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # Round navy badge with a rim in the state's colour
    badge = _vertical_gradient((S, S), NAVY_TOP, NAVY_BOTTOM)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse((6, 6, S - 6, S - 6), fill=255)
    img.paste(badge, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.ellipse((10, 10, S - 10, S - 10), outline=accent + (255,), width=22)

    cx, cy, r = 256, 290, 158  # the duck's head

    # Headphone band goes behind the head
    if state == WATCHING:
        d.arc((cx - r - 22, cy - r - 40, cx + r + 22, cy + r + 4), 192, 348, fill=(30, 36, 50, 255), width=58)
        d.arc((cx - r - 14, cy - r - 32, cx + r + 14, cy + r - 4), 194, 346, fill=accent + (255,), width=34)

    # Head, with a little tuft on top
    d.ellipse((cx - 22, cy - r - 40, cx + 30, cy - r + 30), fill=duck + (255,))
    d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=duck + (255,))
    d.chord((cx - r, cy - r, cx + r, cy + r), 20, 160, fill=shade + (255,))
    d.ellipse((cx - r + 14, cy - r + 4, cx + r - 14, cy + r - 34), fill=duck + (255,))

    # Bill: a wide flat orange oval
    d.rounded_rectangle((cx - 92, cy + 40, cx + 92, cy + 112), radius=36, fill=bill_shade + (255,))
    d.rounded_rectangle((cx - 92, cy + 30, cx + 92, cy + 96), radius=33, fill=bill + (255,))

    # Eyes
    ex, ey = 70, cy - 30
    if state == WATCHING:      # happily closed, like "^ ^"
        for sx in (-1, 1):
            x = cx + sx * ex
            d.arc((x - 40, ey - 22, x + 40, ey + 50), 200, 340, fill=EYE + (255,), width=24)
    elif asleep:               # sleepy closed, like "u u"
        for sx in (-1, 1):
            x = cx + sx * ex
            d.arc((x - 40, ey - 44, x + 40, ey + 20), 20, 160, fill=EYE + (255,), width=22)
    else:                      # open
        for sx in (-1, 1):
            x = cx + sx * ex
            d.ellipse((x - 32, ey - 40, x + 32, ey + 36), fill=EYE + (255,))
            d.ellipse((x - 14, ey - 28, x + 6, ey - 8), fill=(255, 255, 255, 255))

    # What's on the ears
    if state == WATCHING:      # big over-ear cups
        for sx in (-1, 1):
            x = cx + sx * (r + 2)
            d.rounded_rectangle((x - 46, cy - 70, x + 46, cy + 70), radius=38, fill=(30, 36, 50, 255))
            d.rounded_rectangle((x - 34, cy - 58, x + 34, cy + 58), radius=30, fill=accent + (255,))
    elif state == LOWERED:     # small earbuds with stems
        for sx in (-1, 1):
            x = cx + sx * (r - 8)
            d.line((x + sx * 4, cy + 10, x + sx * 12, cy + 100), fill=(245, 245, 245, 255), width=30)
            d.ellipse((x - 42, cy - 48, x + 42, cy + 36), fill=(245, 245, 245, 255))
            d.ellipse((x - 20, cy - 26, x + 20, cy + 14), fill=accent + (255,))
    elif asleep:               # a "z" floating up
        z = (226, 232, 240, 255)
        x0, y0, w = 352, 64, 92
        d.line((x0, y0, x0 + w, y0), fill=z, width=24)
        d.line((x0 + w, y0, x0, y0 + w), fill=z, width=24)
        d.line((x0, y0 + w, x0 + w, y0 + w), fill=z, width=24)

    return img.resize((size, size), Image.LANCZOS)


def save_ico(path: str) -> None:
    big = make_icon(WATCHING, 256)
    big.save(path, sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
