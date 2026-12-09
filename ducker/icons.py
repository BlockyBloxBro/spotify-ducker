"""The logo: a yellow duck listening to music, on a round navy badge. The duck shows the state:

    watching  big headphones, eyes happily closed (music playing normally)
    lowered   small earbuds, eyes open (music turned down for other sound)
    paused    nothing on its ears, eyes open (music paused)
    off       asleep, greyed out, with a "z"
The badge rim takes the state's colour too, so the tray icon reads at 16 px.
Drawn with Pillow at runtime, so there are no image files to ship.
"""
from __future__ import annotations

from PIL import Image, ImageChops, ImageDraw

WATCHING, LOWERED, PAUSED, OFF = "watching", "lowered", "paused", "off"

NAVY_TOP, NAVY_BOTTOM = (36, 46, 68), (18, 23, 36)
ACCENT = {
    WATCHING: (45, 212, 191),   # teal
    LOWERED: (251, 191, 36),    # amber
    PAUSED: (96, 165, 250),     # blue
    OFF: (120, 128, 140),       # grey
}
GREEN_TOP, GREEN_BOTTOM = (60, 190, 110), (18, 110, 78)   # mallard head
GREEN_SHINE = (110, 220, 190)
BILL = (250, 204, 21)
BILL_SHADE = (202, 150, 10)
NAIL = (40, 40, 40)
RING = (245, 245, 245)
CHEST = (128, 70, 45)
EYE = (16, 18, 24)
GEAR = (30, 36, 50)       # headphone band and cup shells
BUD = (245, 245, 245)     # earbuds
OFF_TINT = 0.45           # how much colour the sleeping duck keeps
TILT = {WATCHING: 24, LOWERED: 18, PAUSED: 18, OFF: -16}  # head angle, degrees up


def _vertical_gradient(size, top, bottom):
    g = Image.new("RGBA", (1, size[1]))
    for y in range(size[1]):
        t = y / max(1, size[1] - 1)
        g.putpixel((0, y), tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3)) + (255,))
    return g.resize(size)


def _dim(c, keep):
    grey = int(0.3 * c[0] + 0.59 * c[1] + 0.11 * c[2])
    return tuple(int(grey + (v - grey) * keep) for v in c[:3])


def _head(state, S, col):
    """The head in side view, facing left, bill level. Rotated into place by make_icon."""
    layer = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    hx0, hy0, hx1, hy1 = 176, 86, 396, 296            # head oval
    d = ImageDraw.Draw(layer)
    cx, cy = 334, 196                                 # where the ear is

    if state == WATCHING:      # headphone band arching over the crown, behind the head
        d.arc((hx0 - 18, hy0 - 30, hx1 + 14, hy1 + 6), 196, 330, fill=GEAR + (255,), width=36)
        d.arc((hx0 - 8, hy0 - 20, hx1 + 4, hy1 - 4), 198, 328, fill=ACCENT[state] + (255,), width=14)

    # Bill: broad and flat, pointing left, rounded tip with a dark nail. Its base tucks under the head.
    bill = [(250, 168), (150, 180), (76, 188), (76, 246), (150, 248), (250, 254)]
    d.polygon(bill, fill=col(BILL) + (255,))
    d.ellipse((46, 188, 106, 246), fill=col(BILL) + (255,))
    d.polygon([(250, 236), (76, 232), (76, 246), (250, 254)], fill=col(BILL_SHADE) + (255,))
    d.chord((46, 188, 106, 246), 90, 180, fill=col(BILL_SHADE) + (255,))
    d.ellipse((52, 194, 78, 216), fill=col(NAIL) + (255,))

    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).ellipse((hx0, hy0, hx1, hy1), fill=255)
    layer.paste(_vertical_gradient((S, S), col(GREEN_TOP), col(GREEN_BOTTOM)), (0, 0), mask)
    d = ImageDraw.Draw(layer)
    d.arc((hx0 + 22, hy0 + 14, hx1 - 30, hy1 - 50), 205, 265, fill=col(GREEN_SHINE) + (255,), width=12)

    ex, ey = 244, 156
    if state == WATCHING:      # happily closed
        d.arc((ex - 26, ey - 14, ex + 26, ey + 30), 200, 340, fill=EYE + (255,), width=12)
    elif state == OFF:         # sleepy closed
        d.arc((ex - 26, ey - 30, ex + 26, ey + 14), 20, 160, fill=EYE + (255,), width=12)
    else:                      # open, with a glint
        d.ellipse((ex - 20, ey - 20, ex + 20, ey + 20), fill=EYE + (255,))
        d.ellipse((ex - 10, ey - 12, ex + 2, ey), fill=(255, 255, 255, 255))

    if state == WATCHING:      # over-ear cup, joined up to the band
        d.line((cx + 6, cy - 40, cx + 40, hy0 - 4), fill=GEAR + (255,), width=36)
        d.line((cx + 6, cy - 40, cx + 40, hy0 - 4), fill=ACCENT[state] + (255,), width=14)
        d.ellipse((cx - 54, cy - 64, cx + 54, cy + 64), fill=GEAR + (255,))
        d.ellipse((cx - 38, cy - 48, cx + 38, cy + 48), fill=ACCENT[state] + (255,))
    elif state == LOWERED:     # an earbud with its stem
        d.line((cx + 4, cy + 10, cx + 14, cy + 86), fill=BUD + (255,), width=26)
        d.ellipse((cx - 36, cy - 36, cx + 36, cy + 36), fill=BUD + (255,))
        d.ellipse((cx - 17, cy - 17, cx + 17, cy + 17), fill=ACCENT[state] + (255,))
    return layer


def make_icon(state: str = WATCHING, size: int = 64) -> Image.Image:
    S = 512  # draw big, then shrink for smooth edges
    if state not in ACCENT:
        state = WATCHING
    col = (lambda c: _dim(c, OFF_TINT)) if state == OFF else (lambda c: c)
    accent = ACCENT[state]

    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    disc = Image.new("L", (S, S), 0)
    ImageDraw.Draw(disc).ellipse((6, 6, S - 6, S - 6), fill=255)
    img.paste(_vertical_gradient((S, S), NAVY_TOP, NAVY_BOTTOM), (0, 0), disc)

    # Chest and neck (with the white ring), clipped to the badge
    body = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    b = ImageDraw.Draw(body)
    b.ellipse((150, 420, 520, 640), fill=col(CHEST) + (255,))
    b.polygon([(250, 240), (366, 240), (396, 470), (226, 470)], fill=col(GREEN_BOTTOM) + (255,))
    b.polygon([(236, 386), (382, 386), (386, 414), (232, 414)], fill=col(RING) + (255,))
    img.paste(body, (0, 0), ImageChops.multiply(body.getchannel("A"), disc))

    head = _head(state, S, col).rotate(-TILT[state], resample=Image.BICUBIC, center=(310, 270))
    img.alpha_composite(head)

    d = ImageDraw.Draw(img)
    d.ellipse((10, 10, S - 10, S - 10), outline=accent + (255,), width=22)
    if state == OFF:           # a "z" floating up
        z = (226, 232, 240, 255)
        x0, y0, w = 96, 92, 80
        d.line((x0, y0, x0 + w, y0), fill=z, width=22)
        d.line((x0 + w, y0, x0, y0 + w), fill=z, width=22)
        d.line((x0, y0 + w, x0 + w, y0 + w), fill=z, width=22)

    return img.resize((size, size), Image.LANCZOS)


def save_ico(path: str) -> None:
    big = make_icon(WATCHING, 256)
    big.save(path, sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
