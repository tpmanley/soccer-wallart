"""Christmas poster layouts, used through December (see poster.layouts_for).

Same signature as layouts.py: layout(c, art_box, home: Kit, away: Kit). Everything is drawn in
the six panel colors: blue night skies, white snow, green trees, red and yellow trimmings.
The centre top (about x 140-400, y 62-98) is left clear for poster.py's ribbon.
"""
from __future__ import annotations

import math
import random

from . import motifs
from .canvas import Canvas
from .layouts import Kit, _shield


# ---------------------------------------------------------------------------
# Christmas motifs
# ---------------------------------------------------------------------------
def snowflake(c: Canvas, cx, cy, r, color="white", width=1.6):
    """Six arms, each with a pair of short branches."""
    for i in range(6):
        a = math.radians(i * 60 + 90)
        ex, ey = cx + r * math.cos(a), cy + r * math.sin(a)
        c.line([(cx, cy), (ex, ey)], fill=color, width=width)
        bx, by = cx + r * 0.6 * math.cos(a), cy + r * 0.6 * math.sin(a)
        for side in (-1, 1):
            b = a + side * math.radians(40)
            c.line([(bx, by), (bx + r * 0.3 * math.cos(b), by + r * 0.3 * math.sin(b))], fill=color, width=width)


def snow(c: Canvas, box, seed: int, n: int = 70, keep_clear=(), flakes: int = 6):
    """Scattered snow dots plus a few big flakes; skips points inside keep_clear boxes."""
    x0, y0, x1, y1 = box
    rnd = random.Random(seed)

    def clear(x, y, pad=0):
        return not any(a - pad <= x <= b + pad and t - pad <= y <= u + pad for a, t, b, u in keep_clear)

    for _ in range(n):
        x, y = rnd.uniform(x0 + 4, x1 - 4), rnd.uniform(y0 + 4, y1 - 4)
        if clear(x, y):
            c.ellipse(x, y, rnd.choice((1.6, 2.2, 2.8)), fill="white")
    placed = 0
    for _ in range(200):
        if placed >= flakes:
            break
        x, y = rnd.uniform(x0 + 16, x1 - 16), rnd.uniform(y0 + 16, y1 - 16)
        if clear(x, y, 14):
            snowflake(c, x, y, rnd.uniform(8, 13))
            placed += 1


def tree(c: Canvas, cx, base, h, color="green", star=True, baubles=True):
    """Three stacked tiers with a trunk, a yellow star and a few red baubles."""
    w = h * 0.62
    c.rect(cx - h * 0.06, base - h * 0.12, cx + h * 0.06, base, fill="black")
    tiers = [(0.12, 0.50, 1.0), (0.38, 0.75, 0.78), (0.62, 1.0, 0.55)]
    for lo, hi, scale in tiers:
        yb, yt = base - h * lo, base - h * hi
        c.poly([(cx - w / 2 * scale, yb), (cx + w / 2 * scale, yb), (cx, yt)], fill=color,
               outline="black", width=1.5)
    if baubles:
        for fx, fy in ((-0.18, 0.17), (0.16, 0.22), (-0.08, 0.44), (0.12, 0.48), (0.0, 0.68)):
            c.ellipse(cx + fx * h, base - fy * h, max(2.0, h * 0.035), fill="red")
    if star:
        motifs.star(c, cx, base - h * 1.02, max(6, h * 0.11), "yellow", outline="black")


def snow_ground(c: Canvas, x0, x1, top, bottom, seed: int):
    """Rolling white snowdrifts from `top` down."""
    rnd = random.Random(seed)
    pts = [(x0, bottom)]
    n = 10
    for i in range(n + 1):
        x = x0 + (x1 - x0) * i / n
        pts.append((x, top + rnd.uniform(-6, 6)))
    pts.append((x1, bottom))
    c.poly(pts, fill="white", outline="black", width=2)


def ornament(c: Canvas, cx, cy, r, fill, string_top=None, band="yellow"):
    """A hanging Christmas bauble with a cap and a decorative band."""
    if string_top is not None:
        c.line([(cx, string_top), (cx, cy - r)], fill="black", width=1.5)
    c.ellipse(cx, cy, r, fill=fill, outline="black", width=2)
    if band and band != fill:
        lay = c.layer(fill)
        lay.rect(cx - r, cy - r * 0.18, cx + r, cy + r * 0.18, fill=band)
        c.paste_clipped(lay, lambda md, cc: md.ellipse(cc.P((cx - r + 1, cy - r + 1), (cx + r - 1, cy + r - 1)),
                                                       fill=255))
        c.ellipse(cx, cy, r, outline="black", width=2)
    c.ellipse(cx - r * 0.38, cy - r * 0.38, r * 0.16, fill="white")
    c.rect(cx - r * 0.28, cy - r - 6, cx + r * 0.28, cy - r + 1, fill="yellow", outline="black", width=1.5)


def holly(c: Canvas, cx, cy, s=1.0):
    """Two holly leaves and three red berries."""
    for sgn in (-1, 1):
        pts = []
        for i in range(9):
            t = i / 8
            x = cx + sgn * (4 + 26 * t) * s
            y = cy - 6 * math.sin(math.pi * t) * s - (3 if i % 2 else -2) * s * math.sin(math.pi * t)
            pts.append((x, y))
        for i in range(8, -1, -1):
            t = i / 8
            x = cx + sgn * (4 + 26 * t) * s
            y = cy + 6 * math.sin(math.pi * t) * s + (3 if i % 2 else -2) * s * math.sin(math.pi * t)
            pts.append((x, y))
        c.poly(pts, fill="green", outline="black", width=1.5)
    for dx, dy in ((-4, -4), (4, -4), (0, 3)):
        c.ellipse(cx + dx * s, cy + dy * s, 4.5 * s, fill="red", outline="black", width=1.2)


def candy_stripes(c: Canvas, box, color="red", width=26, gap=26, angle=-35):
    """Diagonal candy-cane stripes of `color` over what's in box."""
    x0, y0, x1, y1 = box
    lay = c.layer(color)
    lay.img.paste(c.img)
    t = math.tan(math.radians(angle))
    h = y1 - y0
    x = x0 - h * abs(t) - width
    while x < x1 + h * abs(t):
        lay.poly([(x, y1), (x + width, y1), (x + width - h * t, y0), (x - h * t, y0)], fill=color)
        x += width + gap
    c.paste_rect(lay, x0, y0, x1, y1)


def wreath(c: Canvas, cx, cy, r, ring=22):
    """A ring of overlapping green leaf circles with red berries and a bow at the bottom."""
    c.ellipse(cx, cy, r + ring / 2 + 3, fill="black")
    c.ellipse(cx, cy, r + ring / 2, fill="green")
    for i in range(28):
        a = math.radians(i * 360 / 28)
        rr = r + (ring * 0.22 if i % 2 else -ring * 0.22)
        c.ellipse(cx + rr * math.cos(a), cy + rr * math.sin(a), ring * 0.32, fill="green", outline="black", width=1)
    for i in range(10):
        a = math.radians(18 + i * 36)
        c.ellipse(cx + r * math.cos(a), cy + r * math.sin(a), 4, fill="red", outline="black", width=1)
    c.ellipse(cx, cy, r - ring / 2, fill="white", outline="black", width=2)
    # bow
    by = cy + r + 2
    c.poly([(cx, by), (cx - 26, by - 14), (cx - 26, by + 14)], fill="red", outline="black", width=2)
    c.poly([(cx, by), (cx + 26, by - 14), (cx + 26, by + 14)], fill="red", outline="black", width=2)
    c.poly([(cx - 3, by), (cx - 14, by + 30), (cx - 5, by + 28)], fill="red", outline="black", width=1.5)
    c.poly([(cx + 3, by), (cx + 14, by + 30), (cx + 5, by + 28)], fill="red", outline="black", width=1.5)
    c.ellipse(cx, by, 6, fill="red", outline="black", width=2)


def lights(c: Canvas, x0, x1, y, sag=14, n=13, colors=("red", "yellow", "blue", "green", "white")):
    """A sagging string of fairy-light bulbs from x0 to x1."""
    pts = [(x0 + (x1 - x0) * i / 40, y + sag * math.sin(math.pi * i / 40)) for i in range(41)]
    c.line(pts, fill="black", width=2)
    for i in range(n):
        t = (i + 0.5) / n
        bx, by = x0 + (x1 - x0) * t, y + sag * math.sin(math.pi * t)
        c.rect(bx - 2, by, bx + 2, by + 4, fill="black")
        c.ellipse(bx, by + 9, 3.6, 5.4, fill=colors[i % len(colors)], outline="black", width=1.2)


# ---------------------------------------------------------------------------
# Layouts
# ---------------------------------------------------------------------------
def snowfall(c: Canvas, box, home: Kit, away: Kit):
    """Snowy night: falling snow, a big moon-ball, snowdrifts, trees, and a player striking it."""
    x0, y0, x1, y1 = box
    cx = (x0 + x1) / 2
    c.rect(x0, y0, x1, y1, fill="blue")
    seed = motifs.seed_of(home.team_id, away.team_id, "snow")
    shields = [(x0 + 20, y0 + 30, x0 + 110, y0 + 140), (x1 - 110, y0 + 30, x1 - 20, y0 + 140)]
    ribbon = (cx - 135, y0 + 4, cx + 135, y0 + 48)
    snow(c, (x0, y0, x1, y1 - 60), seed, n=90, keep_clear=shields + [ribbon], flakes=7)
    # the moon is a ball
    my = y0 + 122
    c.ellipse(cx + 70, my, 50, fill="black")
    motifs.ball(c, cx + 70, my, 46, streaks=None)
    ground = y1 - 46
    # far trees, then drifts, then near trees
    for tx, th in ((x0 + 46, 70), (x0 + 96, 92), (x1 - 92, 96), (x1 - 44, 74)):
        tree(c, tx, ground + 6, th)
    snow_ground(c, x0, x1, ground, y1, seed)
    for tx, th in ((x0 + 148, 58), (x1 - 150, 54)):
        tree(c, tx, ground + 26, th, baubles=False)
    k = 0.86
    hx, hy = cx - 70, y1 - 8 - 94 * k
    motifs.player(c, hx, hy, k, home.shirt, home.shorts, home.trim)
    bx, by = motifs.ball_offset(k)
    motifs.ball(c, hx + bx, hy + by, 17)
    _shield(c, x0 + 28, y0 + 40, home)
    _shield(c, x1 - 98, y0 + 40, away)


def candycane(c: Canvas, box, home: Kit, away: Kit):
    """Candy-cane stripes, a holly wreath framing the ball, and the two players either side."""
    x0, y0, x1, y1 = box
    cx = (x0 + x1) / 2
    c.rect(x0, y0, x1, y1, fill="white")
    candy_stripes(c, box, "red")
    ground = y1 - 18
    wy = y0 + 118
    wreath(c, cx, wy, 56, ring=20)
    motifs.ball(c, cx, wy, 30, streaks=None)
    c.rect(x0, ground, x1, y1, fill="green")
    c.line([(x0, ground), (x1, ground)], fill="white", width=2)
    k = 0.8
    hy = ground - 94 * k + 2
    motifs.player(c, cx - 150, hy, k, home.shirt, home.shorts, home.trim)
    motifs.player(c, cx + 150, hy, k, away.shirt, away.shorts, away.trim, mirror=True)
    _shield(c, x0 + 22, y0 + 34, home, 62, 80)
    _shield(c, x1 - 84, y0 + 34, away, 62, 80)


def ornaments(c: Canvas, box, home: Kit, away: Kit):
    """Green tree-branch backdrop with fairy lights; the ball hangs as the centre bauble among
    baubles in each club's color, with the two players on the snow below."""
    x0, y0, x1, y1 = box
    cx = (x0 + x1) / 2
    c.rect(x0, y0, x1, y1, fill="green")
    motifs.halftone(c, (x0, y0, x1, y1), "black", cx, y0 + 140, inner=200, ramp=80, pitch=10, max_r=2.8)
    lights(c, x0, x1, y0 + 2, sag=22, n=15)

    def bauble_color(kit: Kit, alt: str):
        col = kit.primary if kit.primary != "green" else kit.secondary
        return col if col != "green" else alt
    hc, ac = bauble_color(home, "red"), bauble_color(away, "yellow")
    for bx, by, r, col in ((cx - 140, y0 + 112, 21, hc), (cx - 82, y0 + 186, 17, "red"),
                           (cx + 82, y0 + 182, 17, "yellow"), (cx + 140, y0 + 114, 21, ac)):
        ornament(c, bx, by, r, col, string_top=y0 + 26, band="white" if col != "white" else "red")
    c.line([(cx, y0 + 26), (cx, y0 + 120)], fill="black", width=1.5)
    c.rect(cx - 9, y0 + 116, cx + 9, y0 + 124, fill="yellow", outline="black", width=1.5)
    motifs.ball(c, cx, y0 + 152, 30, streaks=None)
    holly(c, cx, y0 + 206, 1.0)
    ground = y1 - 30
    snow_ground(c, x0, x1, ground, y1, motifs.seed_of(home.team_id, "orn"))
    k = 0.62
    hy = y1 - 8 - 94 * k
    motifs.player(c, cx - 190, hy, k, home.shirt, home.shorts, home.trim)
    motifs.player(c, cx + 190, hy, k, away.shirt, away.shorts, away.trim, mirror=True)
    _shield(c, x0 + 22, y0 + 40, home, 62, 80)
    _shield(c, x1 - 84, y0 + 40, away, 62, 80)


CHRISTMAS_LAYOUTS = {"snowfall": snowfall, "candycane": candycane, "ornaments": ornaments}
