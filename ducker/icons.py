"""The logo: sound-level bars inside a round navy badge. When the music is lowered the bars
drop, when it's paused they turn into a pause sign, and when the app is off they go grey.

    watching  teal bars, full height
    lowered   amber bars, ducked down, with a small down-arrow
    paused    blue pause sign
    off       grey low bars with a slash
Drawn with Pillow at runtime, so there are no image files to ship.
"""
from __future__ import annotations

from PIL import Image, ImageDraw

WATCHING, LOWERED, PAUSED, OFF = "watching", "lowered", "paused", "off"

NAVY_TOP, NAVY_BOTTOM = (36, 46, 68), (18, 23, 36)
BAR_COLORS = {
    WATCHING: ((94, 234, 212), (20, 184, 166)),   # mint to teal
    LOWERED: ((253, 211, 77), (245, 158, 11)),    # yellow to amber
    PAUSED: ((125, 211, 252), (59, 130, 246)),    # sky to blue
    OFF: ((156, 163, 175), (107, 114, 128)),      # greys
}
HEIGHTS = {
    WATCHING: (0.38, 0.66, 1.0, 0.66, 0.38),
    LOWERED: (0.22, 0.30, 0.38, 0.30, 0.22),
    OFF: (0.22, 0.30, 0.38, 0.30, 0.22),
}


def _vertical_gradient(size, top, bottom):
    g = Image.new("RGBA", (1, size[1]))
    for y in range(size[1]):
        t = y / max(1, size[1] - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,))
    return g.resize(size)


def make_icon(state: str = WATCHING, size: int = 64) -> Image.Image:
    S = 512  # draw big, then shrink for smooth edges
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))

    # Round navy badge with a soft rim
    badge = _vertical_gradient((S, S), NAVY_TOP, NAVY_BOTTOM)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse((8, 8, S - 8, S - 8), fill=255)
    img.paste(badge, (0, 0), mask)
    d = ImageDraw.Draw(img)
    d.ellipse((8, 8, S - 8, S - 8), outline=(255, 255, 255, 40), width=10)

    top, bottom = BAR_COLORS.get(state, BAR_COLORS[WATCHING])
    bars = Image.new("L", (S, S), 0)
    bd = ImageDraw.Draw(bars)

    if state == PAUSED:
        bd.rounded_rectangle((170, 150, 230, 362), radius=30, fill=255)
        bd.rounded_rectangle((282, 150, 342, 362), radius=30, fill=255)
    else:
        base = 384
        w, gap, max_h = 52, 18, 262
        x0 = (S - (5 * w + 4 * gap)) // 2
        for i, h in enumerate(HEIGHTS[state]):
            x = x0 + i * (w + gap)
            bd.rounded_rectangle((x, base - int(max_h * h), x + w, base), radius=w // 2, fill=255)

    color = _vertical_gradient((S, S), top, bottom)
    img.paste(color, (0, 0), bars)

    if state == LOWERED:  # small down-arrow above the ducked bars
        d.polygon([(196, 190), (316, 190), (256, 252)], fill=top + (255,))
        d.rounded_rectangle((236, 116, 276, 200), radius=12, fill=top + (255,))
    elif state == OFF:
        d.line((130, 382, 382, 130), fill=NAVY_BOTTOM + (255,), width=46)
        d.line((130, 382, 382, 130), fill=(209, 213, 219, 255), width=24)

    return img.resize((size, size), Image.LANCZOS)


def save_ico(path: str) -> None:
    big = make_icon(WATCHING, 256)
    big.save(path, sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
