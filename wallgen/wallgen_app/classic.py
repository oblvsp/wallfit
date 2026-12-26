"""Классический режим: демосцен-обои из upstream curly-tribble.

Техники остались те же (построчные буферы), но апскейл, композиция панелей
и запись PNG делает Pillow — вместо самописного zlib-писателя из upstream.
Каждая панель рисуется в низком разрешении и растягиваетсяNearest, поэтому
пиксель-арт остаётся честным.
"""

from __future__ import annotations

import colorsys
import math
import random
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, PngImagePlugin

from . import palettes
from .engine import DeskGeometryError

TAU = 2.0 * math.pi

BAYER4 = (
    (0, 8, 2, 10),
    (12, 4, 14, 6),
    (3, 11, 1, 9),
    (15, 7, 13, 5),
)

C64 = [
    (0, 0, 0), (255, 255, 255), (136, 57, 50), (103, 182, 189),
    (139, 63, 150), (85, 160, 73), (64, 49, 141), (191, 206, 114),
    (139, 84, 41), (87, 66, 0), (184, 105, 98), (80, 80, 80),
    (120, 120, 120), (148, 224, 137), (120, 105, 196), (159, 159, 159),
]

_ZX = [
    (0, 0, 0), (0, 0, 205), (205, 0, 0), (205, 0, 205),
    (0, 205, 0), (0, 205, 205), (205, 205, 0), (205, 205, 205),
]
ZX = _ZX + [(0, 0, 0)] + [
    (min(255, r + 50), min(255, g + 50), min(255, b + 50)) for r, g, b in _ZX[1:]
]

EGA = [
    (0, 0, 0), (0, 0, 170), (0, 170, 0), (0, 170, 170),
    (170, 0, 0), (170, 0, 170), (170, 85, 0), (170, 170, 170),
    (85, 85, 85), (85, 85, 255), (85, 255, 85), (85, 255, 255),
    (255, 85, 85), (255, 85, 255), (255, 255, 85), (255, 255, 255),
]

GB = [(15, 56, 15), (48, 98, 48), (139, 172, 15), (155, 188, 15)]
GRAY4 = [(0, 0, 0), (74, 74, 74), (152, 152, 152), (232, 232, 232)]

FIRE = []
for _i in range(32):
    _t = _i / 31.0
    if _t < 0.33:
        FIRE.append((int(255 * _t / 0.33), 0, 0))
    elif _t < 0.66:
        FIRE.append((255, int(255 * (_t - 0.33) / 0.33), 0))
    else:
        FIRE.append((255, 255, int(255 * (_t - 0.66) / 0.34)))

ICE = []
for _i in range(16):
    _t = _i / 15.0
    ICE.append((int(12 + 68 * _t * _t), int(18 + 196 * _t), int(48 + 207 * _t)))

SYNTH = [
    (10, 5, 25), (25, 10, 45), (45, 15, 70), (70, 20, 90),
    (95, 25, 105), (125, 30, 115), (155, 40, 120), (185, 55, 120),
    (215, 75, 115), (235, 100, 105), (245, 130, 95), (250, 160, 80),
    (250, 190, 70), (250, 215, 60), (255, 235, 120), (255, 250, 200),
]

COPPER = [
    (0, 0, 0), (28, 0, 0), (58, 8, 0), (92, 22, 0), (128, 44, 0),
    (165, 74, 6), (200, 110, 18), (228, 150, 36), (248, 190, 70),
    (255, 220, 120), (255, 242, 180), (255, 252, 230),
]

AMIGA32 = []
for _v in (0.25, 0.5, 0.75, 1.0):
    for _h in (0.0, 0.08, 0.16, 0.33, 0.5, 0.58, 0.75):
        _r, _g, _b = colorsys.hsv_to_rgb(_h, 0.78, _v)
        AMIGA32.append((int(_r * 255), int(_g * 255), int(_b * 255)))
AMIGA32 += [(0, 0, 0), (64, 64, 64), (128, 128, 128), (255, 255, 255)]


# --------------------------------------------------------------------------
# Геометрия холста


@dataclass(frozen=True)
class Panel:
    """Одна панель на полотне: её канвас-прямоугольник и шаг низкого буфера."""

    x: int
    y: int
    w: int
    h: int
    step: int

    @property
    def low(self) -> tuple[int, int]:
        return self.w // self.step, self.h // self.step


@dataclass(frozen=True)
class Geometry:
    canvas_w: int
    canvas_h: int
    panels: tuple[Panel, ...]

    def low(self, panel: int) -> tuple[int, int]:
        return self.panels[panel].low

    def panel_geometry(self, panel: int) -> tuple[int, int, int, int, int]:
        p = self.panels[panel]
        return p.x, p.y, p.w, p.h, p.step

    def canvas_row(self, frac: float, panel: int) -> int:
        p = self.panels[panel]
        return int((frac * self.canvas_h - p.y) / p.step)

    def canvas_frac(self, y: int, panel: int) -> float:
        p = self.panels[panel]
        return max(0.0, min(1.0, (p.y + y * p.step) / self.canvas_h))

    @classmethod
    def from_desk(cls, desk) -> "Geometry":
        """Панели берутся из probe --json по порядку канваса; третья — такая же, как первые две.

        Правила прежней пары («левая на всю высоту полотна», `half = width // 2`)
        здесь ломаются на самих числах: портретная панель выше всех, а её `y`
        вообще равен нулю, так что высота каждой панели берётся из её же rect.
        """
        panels = sorted(desk.panels, key=lambda p: (p.canvas[0], p.canvas[1]))
        return cls(
            desk.canvas_w,
            desk.canvas_h,
            tuple(
                Panel(p.canvas[0], p.canvas[1], p.canvas[2], p.canvas[3],
                      6 if p.canvas[2] >= p.canvas[3] else 8)
                for p in panels
            ),
        )


# --------------------------------------------------------------------------
# Примитивы (буферы остаются как в upstream)


def clamp(v, lo=0.0, hi=1.0):
    return lo if v < lo else hi if v > hi else v


def ramp(pal, t, dither=False, x=0, y=0):
    n = len(pal)
    v = clamp(t) * n
    if dither:
        v += (BAYER4[y & 3][x & 3] / 16.0 - 0.5) * 0.7
    i = int(v)
    if i < 0:
        i = 0
    elif i >= n:
        i = n - 1
    return pal[i]


def draw_line(rows, w, h, x0, y0, x1, y1, color):
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    while True:
        if 0 <= x0 < w and 0 <= y0 < h:
            i = x0 * 3
            rows[y0][i : i + 3] = bytes(color)
        if x0 == x1 and y0 == y1:
            break
        e2 = 2 * err
        if e2 >= dy:
            err += dy
            x0 += sx
        if e2 <= dx:
            err += dx
            y0 += sy


def fill_poly(rows, w, h, pts, color, alpha):
    ys = [p[1] for p in pts]
    ymin = max(0, int(math.floor(min(ys))))
    ymax = min(h - 1, int(math.ceil(max(ys))))
    for y in range(ymin, ymax + 1):
        xs = []
        for i in range(len(pts)):
            x0, y0 = pts[i]
            x1, y1 = pts[(i + 1) % len(pts)]
            if (y0 <= y < y1) or (y1 <= y < y0):
                t = (y - y0) / (y1 - y0)
                xs.append(x0 + t * (x1 - x0))
        xs.sort()
        for j in range(0, len(xs) - 1, 2):
            for x in range(max(0, int(xs[j])), min(w - 1, int(xs[j + 1])) + 1):
                i = x * 3
                row = rows[y]
                row[i] = int(row[i] * (1 - alpha) + color[0] * alpha)
                row[i + 1] = int(row[i + 1] * (1 - alpha) + color[1] * alpha)
                row[i + 2] = int(row[i + 2] * (1 - alpha) + color[2] * alpha)


def quantize(rows, pal):
    for y, row in enumerate(rows):
        for x in range(len(row) // 3):
            i = x * 3
            r, g, b = row[i], row[i + 1], row[i + 2]
            off = (BAYER4[y & 3][x & 3] / 16.0 - 0.5) * 32
            best = 0
            bd = 1e18
            for k, (pr, pg, pb) in enumerate(pal):
                dr = r + off - pr
                dg = g + off - pg
                db = b + off - pb
                d = dr * dr + dg * dg + db * db
                if d < bd:
                    bd = d
                    best = k
            row[i : i + 3] = bytes(pal[best])


# --------------------------------------------------------------------------
# Техники


def t_copper(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 13 + panel)
    ph = rng.random() * TAU
    centers = [0.20 + 0.30 * i + 0.05 * math.sin(ph + i * 2.1) for i in range(3)]
    sigma = 0.045
    rows = []
    for y in range(h):
        ny = y / max(1, h - 1)
        v = 0.03
        for i, c in enumerate(centers):
            d = (ny - c) / sigma
            v += math.exp(-0.5 * d * d) * (0.80 + 0.20 * math.sin(ny * 14 + ph + i * 1.3))
        row = bytearray()
        for x in range(w):
            ex = 2.0 * x / max(1, w - 1) - 1.0
            row.extend(ramp(pal, clamp(v) * (1.0 - 0.18 * ex * ex)))
        rows.append(row)
    return rows


RASTER_COLORS = (9, 8, 2, 7, 13, 3, 14, 6, 4, 5)


def t_raster(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 17 + panel)
    ph = rng.random() * TAU
    nbar = 10 if panel else 7
    barh = max(2, h // nbar)
    order = list(RASTER_COLORS)
    rng.shuffle(order)
    shift = int(ph / TAU * len(order))
    rows = []
    for y in range(h):
        b = min(nbar - 1, y // barh)
        inner = (y % barh) / max(1, barh - 1)
        core = math.sin(inner * math.pi) ** 0.6
        col = pal[order[(b + shift) % len(order)]]
        scale = 0.30 + 0.70 * core
        rgb = tuple(int(c * scale) for c in col)
        if barh >= 6 and abs(inner - 0.5) < 0.5 / barh:
            rgb = tuple(min(255, int(c + (255 - c) * 0.55)) for c in col)
        rows.append(bytearray(rgb) * w)
    return rows


def t_plasma(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 19 + panel)
    ph = rng.random() * TAU
    cx, cy = w / 2, h / 2
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            v = (
                math.sin(x / 12 + ph)
                + math.sin(y / 7 + ph * 1.3)
                + math.sin((x + y) / 11 + ph * 0.7)
                + math.sin(math.hypot(x - cx, y - cy) / 7 + ph * 1.7)
            ) / 4
            row.extend(ramp(pal, 0.5 + 0.5 * v, True, x, y))
        rows.append(row)
    return rows


def t_fire(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 23 + panel)
    sw = max(24, w // 2)
    buf = [[0] * (sw + 2) for _ in range(h + 1)]
    frames = int(h * 0.8)
    for it in range(frames):
        bottom = buf[h]
        for x in range(1, sw + 1):
            bottom[x] = 200 + rng.randrange(56)
        for y in range(h, 0, -1):
            src = buf[y]
            dst = buf[y - 1]
            for x in range(1, sw + 1):
                v = (src[x - 1] + 2 * src[x] + src[x + 1]) >> 2
                v -= 1 + ((x * 13 + it * 5) % 11 == 0)
                dst[x] = v if v > 0 else 0
    rows = []
    scale = max(1, w // sw)
    for y in range(h):
        row = bytearray()
        col = ramp(pal, 0.0)
        for x in range(1, sw + 1):
            col = ramp(pal, max(0.0, buf[y][x] / 255.0 - 0.04))
            row += bytes(col) * scale
        # sw*scale < w при нечётной ширине: хвост добивается последним столбцом,
        # иначе compose() зовёт Image.frombytes на короткую строку и падает.
        rows.append((bytes(row) + bytes(col) * w)[: w * 3])
    return rows


def t_starfield(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 29 + panel)
    rows = [bytearray(ramp(pal, 0.02)) * w for _ in range(h)]
    for _ in range(w * h // 140):
        sx, sy = rng.random(), rng.random()
        x, y = int(sx * w), int(sy * h)
        z = rng.random()
        b = 1.0 - z
        length = 1 + int(6 * b)
        col = ramp(pal, 0.40 + 0.58 * b)
        draw_line(
            rows, w, h, x, y,
            x + int((sx - 0.5) * length), y + int((sy - 0.5) * length), col,
        )
    pcx = w * (0.58 + 0.14 * rng.random())
    pcy = h * 0.36
    pr = min(w, h) * 0.24
    for y in range(h):
        dy = (y - pcy) / pr
        for x in range(w):
            dx = (x - pcx) / pr
            d2 = dx * dx + dy * dy
            if d2 > 1.16:
                continue
            i = x * 3
            if d2 <= 1.0:
                nz = math.sqrt(1.0 - d2)
                light = max(0.0, -0.55 * dx - 0.45 * dy + nz * 0.8)
                rows[y][i : i + 3] = bytes(ramp(pal, 0.10 + 0.78 * light, True, x, y))
            else:
                rows[y][i : i + 3] = bytes(ramp(pal, 0.28))
    return rows


def t_tunnel(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 31 + panel)
    ph = rng.random() * TAU
    rows = []
    for y in range(h):
        dy = (y - h / 2) / (h / 2)
        row = bytearray()
        for x in range(w):
            dx = (x - w / 2) / (w / 2)
            r = math.hypot(dx, dy)
            if r < 0.05:
                row.extend(ramp(pal, 1.0))
                continue
            u = math.atan2(dy, dx) / TAU + 0.5
            v = min(0.8 / r + ph * 0.35, 60.0)
            ring = int(v * 3.0) & 1
            spoke = int(u * 20 + v * 0.12) & 1
            shade = clamp(1.15 - r)
            t = (0.18 + 0.58 * shade) * (0.60 + 0.26 * ring + 0.14 * spoke)
            t += 0.30 * max(0.0, 1.0 - r * 4.0) ** 2
            row.extend(ramp(pal, clamp(t), False, x, y))
        rows.append(row)
    return rows


def t_rotozoom(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 37 + panel)
    ph = rng.random() * TAU
    ang = 0.9 * math.sin(ph)
    zoom = 1.6 + 0.35 * math.sin(ph * 1.7)
    ca, sa = math.cos(ang), math.sin(ang)
    tw = 32
    tex = []
    for ty in range(tw):
        col = []
        for tx in range(tw):
            dx = tx - tw / 2
            dy = ty - tw / 2
            ring = int(math.hypot(dx, dy)) & 1
            spoke = int((math.atan2(dy, dx) / TAU + 0.5) * 8) & 1
            col.append(0.85 if ring ^ spoke else 0.15)
        tex.append(col)
    cx, cy = w / 2, h / 2
    k = tw / max(w, h) * 1.4
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            dx = (x - cx) / zoom
            dy = (y - cy) / zoom
            u = ca * dx - sa * dy
            v = sa * dx + ca * dy
            tx = int(u * k + ph * 3) % tw
            ty = int(v * k) % tw
            row.extend(ramp(pal, tex[ty][tx], True, x, y))
        rows.append(row)
    return rows


def t_twister(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 41 + panel)
    ph = rng.random() * TAU
    rows = []
    for y in range(h):
        off = 0.35 * w * math.sin(y / h * TAU + ph)
        row = bytearray()
        for x in range(w):
            u = (x + off + 0.1 * w * math.sin(y / h * TAU * 2 + x / w * TAU)) % w
            t = 0.5 + 0.5 * math.sin(u / w * TAU * 3 + ph)
            shade = 0.55 + 0.45 * math.sin(u / w * TAU * 3 + ph + 1.2)
            row.extend(ramp(pal, t * shade, True, x, y))
        rows.append(row)
    return rows


GLENZ_COLORS = (12, 10, 11, 13, 14, 9, 15, 6)


def t_glenz(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 43 + panel)
    ph = rng.random() * TAU
    rows = []
    for y in range(h):
        t = y / max(1, h - 1)
        row = bytearray()
        for x in range(w):
            ex = abs(2.0 * x / max(1, w - 1) - 1.0)
            row.extend(ramp(pal, 0.10 + 0.20 * (1.0 - ex) + 0.12 * t, True, x, y))
        rows.append(row)
    for n in range(8):
        cx = w * (0.5 + 0.30 * math.sin(ph + n * 1.9))
        cy = h * (0.5 + 0.28 * math.cos(ph * 1.3 + n * 1.1))
        rad = min(w, h) * (0.20 + 0.16 * ((n * 37) % 11) / 11.0)
        sides = 3 + (n & 1)
        pts = []
        for k in range(sides):
            a = ph * (1 + n * 0.1) + n + k * TAU / sides
            pts.append((cx + rad * math.cos(a), cy + rad * math.sin(a)))
        fill_poly(rows, w, h, pts, pal[GLENZ_COLORS[n % len(GLENZ_COLORS)]], 0.45)
        for k in range(sides):
            x0, y0 = pts[k]
            x1, y1 = pts[(k + 1) % sides]
            draw_line(rows, w, h, int(x0), int(y0), int(x1), int(y1), pal[15])
    quantize(rows, pal)
    return rows


def t_boing(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 47 + panel)
    ph = rng.random() * TAU
    floor = min(h - 2, geo.canvas_row(0.86, panel))
    r = min(w, h) * 0.22
    cx = w * 0.5 + 0.06 * w * math.sin(ph * 0.7)
    cy = floor - r - 0.45 * floor * abs(math.sin(ph * 1.3))
    rows = []
    for y in range(h):
        row = bytearray()
        k = y / max(1, h - 1)
        if y < floor:
            top = (8, 10, 34)
            low = (58, 36, 104)
            mixv = clamp(k * 1.6)
            base = tuple(int(top[c] + (low[c] - top[c]) * mixv) for c in range(3))
            for x in range(w):
                ex = abs(2.0 * x / max(1, w - 1) - 1.0)
                row.extend(bytes(int(c * (1.0 - 0.30 * ex * ex)) for c in base))
        else:
            row.extend(bytes((10, 8, 20)) * w)
        rows.append(row)
    sy = floor
    ry = max(2, int(r) // 7)
    for y in range(max(0, sy - ry), min(h, sy + ry + 1)):
        for x in range(max(0, int(cx - r * 0.9)), min(w, int(cx + r * 0.9))):
            if ((x - cx) / (r * 0.9)) ** 2 + ((y - sy) / ry) ** 2 <= 1.0:
                i = x * 3
                rows[y][i : i + 3] = bytes(c // 3 for c in rows[y][i : i + 3])
    red = (206, 42, 42)
    white = (238, 238, 232)
    lx, ly, lz = -0.45, -0.55, 0.70
    for y in range(max(0, int(cy - r)), min(h, int(cy + r) + 1)):
        dy = (y - cy) / r
        for x in range(max(0, int(cx - r)), min(w, int(cx + r) + 1)):
            dx = (x - cx) / r
            d2 = dx * dx + dy * dy
            if d2 > 1.0:
                continue
            nz = math.sqrt(1.0 - d2)
            u = math.atan2(dx, nz)
            v = math.atan2(dy, nz)
            cu = int((u / math.pi + 1.0) * 6)
            cv = int((v / math.pi + 1.0) * 6)
            light = 0.20 + 0.80 * max(0.0, lx * dx + ly * dy + lz * nz)
            base = red if (cu + cv) & 1 else white
            i = x * 3
            rows[y][i : i + 3] = bytes(int(c * light) for c in base)
    return rows


def t_metaballs(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 53 + panel)
    ph = rng.random() * TAU
    base = min(w, h)
    balls = [
        (
            w * (0.18 + 0.64 * rng.random()),
            h * (0.20 + 0.60 * rng.random()),
            base * rng.uniform(0.12, 0.19),
            rng.random() * TAU,
            rng.uniform(0.5, 1.2),
        )
        for _ in range(5)
    ]
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            f = 0.0
            for bx, by, br, bp, sp in balls:
                cx = bx + 0.14 * w * math.sin(ph * sp + bp)
                cy = by + 0.14 * h * math.cos(ph * sp + bp * 1.3)
                dx = x - cx
                dy = y - cy
                f += (br * br) / (dx * dx + dy * dy + br * br * 0.08)
            t = clamp((math.log(f + 1.0) - 0.30) * 0.42)
            row.extend(ramp(pal, t, True, x, y))
        rows.append(row)
    return rows


def t_xor(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 59 + panel)
    ph = rng.random() * TAU
    ox = int(13 * math.sin(ph))
    oy = int(11 * math.cos(ph))
    rows = []
    for y in range(h):
        row = bytearray()
        for x in range(w):
            v = (((x + ox) // 4) ^ ((y + oy) // 4)) & 3
            row.extend(ramp(pal, v / 3.0, False, x, y))
        rows.append(row)
    return rows


def t_mandelbrot(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 61 + panel)
    maxit = 70
    ys = 2.3
    xs = ys * w / h
    if panel == 0:
        x0 = -0.65 - xs / 2
        y0 = -ys / 2
        julia = None
    else:
        a = 0.35 + rng.random() * 1.2
        julia = (0.7885 * math.cos(a), 0.7885 * math.sin(a))
        ys = 1.6
        xs = ys * w / h
        x0, y0 = -xs / 2, -ys / 2
    rows = []
    for py in range(h):
        cy = y0 + ys * py / (h - 1)
        row = bytearray()
        for px in range(w):
            cx = x0 + xs * px / (w - 1)
            if julia is None:
                zx = zy = 0.0
                ccx, ccy = cx, cy
            else:
                zx, zy = cx, cy
                ccx, ccy = julia
            i = 0
            while i < maxit:
                zx2 = zx * zx
                zy2 = zy * zy
                if zx2 + zy2 >= 4.0:
                    break
                zy = 2.0 * zx * zy + ccy
                zx = zx2 - zy2 + ccx
                i += 1
            if i >= maxit:
                row.extend(bytes((0, 0, 0)))
                continue
            m = zx * zx + zy * zy
            if m > 1e-12:
                mu = i + 1.0 - math.log(math.log(m) * 0.5 / math.log(2.0)) / math.log(2.0)
            else:
                mu = i
            t = (mu / 24.0) % 1.0
            row.extend(ramp(pal, t, True, px, py))
        rows.append(row)
    return rows


def t_mode7(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 67)
    ph = rng.random() * TAU
    ox, oy, _w, _h, step = geo.panel_geometry(panel)
    hc = 0.40 * geo.canvas_h
    rows = []
    for y in range(h):
        cy = oy + y * step
        row = bytearray()
        if cy < hc:
            t = 0.10 + 0.60 * (cy / hc) ** 2
            for x in range(w):
                t2 = t + 0.04 * math.sin((ox + x * step) / geo.canvas_w * 5 + ph)
                if cy < hc * 0.55 and rng.random() < 0.004:
                    t2 = 0.95
                row.extend(ramp(pal, t2, True, x, y))
        else:
            dz = (cy - hc) / (geo.canvas_h - hc)
            dist = cy - hc + 1.0
            zw = 400.0 / dist
            for x in range(w):
                xw = (ox + x * step - geo.canvas_w / 2) / dist
                check = (int(xw * 2.0) + int(zw * 2.0)) & 1
                t = 0.04 + (0.28 if check else 0.0) * dz
                row.extend(ramp(pal, t, False, x, y))
        rows.append(row)
    return rows


PETSCII_GLYPHS = (
    (0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00),
    (0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF),
    (0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55, 0xAA, 0x55),
    (0x18, 0x3C, 0x7E, 0xFF, 0xFF, 0x7E, 0x3C, 0x18),
    (0x81, 0x42, 0x24, 0x18, 0x18, 0x24, 0x42, 0x81),
    (0xFF, 0x81, 0x81, 0x81, 0x81, 0x81, 0x81, 0xFF),
    (0x18, 0x18, 0x18, 0xFF, 0xFF, 0x18, 0x18, 0x18),
    (0x0F, 0x0F, 0x0F, 0x0F, 0xF0, 0xF0, 0xF0, 0xF0),
    (0x3C, 0x66, 0xC3, 0x81, 0x81, 0xC3, 0x66, 0x3C),
    (0x7E, 0x42, 0x42, 0x42, 0x42, 0x42, 0x42, 0x7E),
    (0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00, 0xFF, 0x00),
    (0xCC, 0xCC, 0x33, 0x33, 0xCC, 0xCC, 0x33, 0x33),
)


def t_petscii(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 71 + panel)
    ph = rng.random() * TAU
    rows = [bytearray(pal[0]) * w for _ in range(h)]
    cols, lines = w // 8, h // 8
    for cy in range(lines):
        for cx in range(cols):
            v = 0.5 + 0.5 * math.sin(cx * 0.5 + ph) * math.cos(cy * 0.4 + ph)
            g = PETSCII_GLYPHS[int(v * (len(PETSCII_GLYPHS) - 1))]
            ink = pal[1 + int(v * 14)]
            paper = pal[int((1.0 - v) * 15)]
            for yy in range(8):
                bits = g[yy]
                by = cy * 8 + yy
                for xx in range(8):
                    bx = cx * 8 + xx
                    if by < h and bx < w:
                        col = ink if (bits >> (7 - xx)) & 1 else paper
                        i = bx * 3
                        rows[by][i : i + 3] = bytes(col)
    border = 4
    for y in range(h):
        for x in range(w):
            if x < border or x >= w - border or y < border or y >= h - border:
                i = x * 3
                rows[y][i : i + 3] = bytes(pal[14])
    return rows


def t_vectors(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 73 + panel)
    ph = rng.random() * TAU
    rows = [bytearray(ramp(pal, 0.02)) * w for _ in range(h)]
    for _ in range(w * h // 90):
        x, y = rng.randrange(w), rng.randrange(h)
        rows[y][x * 3 : x * 3 + 3] = bytes(ramp(pal, 0.30 + 0.65 * rng.random()))
    horizon = max(4, min(h - 2, geo.canvas_row(0.62, panel)))
    for y in range(horizon, h):
        fog = (y - horizon) / max(1, h - horizon)
        for k in range(-7, 8):
            x = int(w / 2 + k * w * 0.10 / (fog + 0.12))
            if 0 <= x < w:
                rows[y][x * 3 : x * 3 + 3] = bytes(ramp(pal, 0.16 + 0.50 * fog))
    verts = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
    edges = [
        (0, 2), (0, 3), (0, 4), (0, 5), (1, 2), (1, 3),
        (1, 4), (1, 5), (2, 4), (4, 3), (3, 5), (5, 2),
    ]
    ay, ax = ph, ph * 0.6
    cy_, sy_ = math.cos(ay), math.sin(ay)
    cx_, sx_ = math.cos(ax), math.sin(ax)
    pts = []
    for vx, vy, vz in verts:
        vx, vz = cy_ * vx - sy_ * vz, sy_ * vx + cy_ * vz
        vy, vz = cx_ * vy - sx_ * vz, sx_ * vy + cx_ * vz
        d = 3.2 + vz
        px = int(w / 2 + vx * min(w, h) * 1.65 / d)
        py = int(h / 2 + vy * min(w, h) * 1.65 / d)
        pts.append((px, py, vz))
    for i, j in edges:
        z = (pts[i][2] + pts[j][2]) * 0.5
        col = ramp(pal, 0.55 + 0.40 * (z + 1.0) * 0.5)
        draw_line(rows, w, h, pts[i][0], pts[i][1], pts[j][0], pts[j][1], col)
        draw_line(rows, w, h, pts[i][0] + 1, pts[i][1], pts[j][0] + 1, pts[j][1], col)
    return rows


def t_vu(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 79 + panel)
    ph = rng.random() * TAU
    rows = []
    for y in range(h):
        row = bytearray()
        yf = geo.canvas_frac(y, panel)
        r = 4 + 10 * yf
        g = 6 + 46 * yf
        b = 28 + 62 * yf
        for x in range(w):
            k = 1.0 + 0.10 * math.sin(x / w * TAU * 2 + ph + yf * 3.0)
            row.extend((int(r * k), int(g * k), int(b * k)))
        rows.append(row)
    base = geo.canvas_row(0.78, panel)
    top = geo.canvas_row(0.22, panel)
    segs = 14
    lx = int(w * 0.50)
    lw = max(2, w // 20)
    for s in range(segs + 1):
        yy = int(base - s * (base - top) / segs)
        idx = 10 if s < 8 else (14 if s < 11 else 12)
        wide = lw * (2 if s % 4 == 0 else 1)
        for y in range(max(0, yy), min(h, yy + 1)):
            for x in range(lx - wide, lx + wide + 1):
                if 0 <= x < w:
                    rows[y][x * 3 : x * 3 + 3] = bytes(pal[idx])
    for ch in range(2):
        cx = int(w * (0.36 + 0.28 * ch))
        bw = max(6, w // 8)
        level = 0.45 + 0.40 * (0.5 + 0.5 * math.sin(ph + ch * 2.1))
        peak = min(0.97, level + 0.10)
        for x in range(max(0, cx - bw // 2), min(w, cx + bw // 2)):
            for yy in (top - 1, base):
                if 0 <= yy < h:
                    rows[yy][x * 3 : x * 3 + 3] = bytes(pal[8])
        for s in range(segs):
            y1 = int(base - s * (base - top) / segs)
            y0 = int(base - (s + 1) * (base - top) / segs)
            on = (s + 0.5) / segs < level
            if s < 8:
                idx = 10 if on else 8
            elif s < 11:
                idx = 14 if on else 8
            else:
                idx = 12 if on else 8
            gap = max(1, (y1 - y0) // 5)
            for y in range(y0 + gap, y1):
                for x in range(cx - bw // 2, cx + bw // 2):
                    if 0 <= x < w:
                        rows[y][x * 3 : x * 3 + 3] = bytes(pal[idx])
        ps = max(0, int(peak * segs) - 1)
        py = int(base - (ps + 1) * (base - top) / segs)
        for x in range(max(0, cx - bw // 2 - 2), min(w, cx + bw // 2 + 2)):
            for yy in (py, py + 1):
                if 0 <= yy < h:
                    rows[yy][x * 3 : x * 3 + 3] = bytes(pal[15])
        span = base - top
        for s in range(segs // 2):
            y0 = int(base + 2 + s * span / (segs * 3))
            y1 = int(base + 2 + (s + 1) * span / (segs * 3))
            src_y = 2 * base - (y0 + y1) // 2
            for y in range(y0, min(y1, h)):
                for x in range(cx - bw // 2, cx + bw // 2):
                    if 0 <= x < w and 0 <= src_y < h:
                        i = x * 3
                        rows[y][i : i + 3] = bytes(c // 3 for c in rows[src_y][i : i + 3])
    for x in range(w):
        rows[base][x * 3 : x * 3 + 3] = bytes(pal[15])
    return rows


def t_palette(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 83 + panel)
    ph = rng.random() * TAU
    rows = []
    for y in range(h):
        row = bytearray()
        yf = geo.canvas_frac(y, panel)
        for x in range(w):
            xf = x / max(1, w - 1)
            t = yf + 0.22 * (1.0 - xf) if panel == 0 else yf + 0.22 * xf
            t += 0.03 * math.sin(x / w * TAU + ph)
            row.extend(ramp(pal, t, True, x, y))
        rows.append(row)
    step = geo.panels[panel].step
    ref_w, ref_h = geo.low(0)
    band = max(2, int(round(ref_w / step)))
    vstep = max(2, int(round(ref_h / step)))
    for y in range(h):
        for x in range(w):
            if y % band < 1 or x % vstep < 1:
                i = x * 3
                rows[y][i : i + 3] = bytes(pal[0])
    sh = max(3, h // 12)
    n = len(pal)
    sw = max(2, (w // 2) // n)
    x0 = w // 8
    for k in range(n):
        c = bytes(pal[k])
        for y in range(h - sh, h):
            for x in range(x0 + k * sw, min(w, x0 + (k + 1) * sw)):
                i = x * 3
                rows[y][i : i + 3] = c
    return rows


def t_zx_clash(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 89 + panel)
    cell = 8
    rows = [bytearray(pal[0]) * w for _ in range(h)]
    for cy in range(h // cell + 1):
        for cx in range(w // cell + 1):
            ink = 1 + rng.randrange(15)
            paper = rng.randrange(16)
            if ink == paper:
                paper = 0
            pattern = rng.randrange(4)
            for yy in range(cell):
                by = cy * cell + yy
                if by >= h:
                    break
                for xx in range(cell):
                    bx = cx * cell + xx
                    if bx >= w:
                        break
                    if pattern == 0:
                        on = (xx + yy) & 1
                    elif pattern == 1:
                        on = xx == yy
                    elif pattern == 2:
                        on = xx < 3 or yy < 3
                    else:
                        on = (xx * 3 + yy * 5) % 7 < 3
                    col = pal[ink] if on else pal[paper]
                    i = bx * 3
                    rows[by][i : i + 3] = bytes(col)
    border = 8
    for y in range(h):
        for x in range(w):
            if x < border or x >= w - border or y < border or y >= h - border:
                i = x * 3
                rows[y][i : i + 3] = bytes(pal[0])
    return rows


def t_copper_sky(w, h, seed, panel, pal, geo):
    rng = random.Random(seed * 97)
    ph = rng.random() * TAU
    ox, oy, _w, _h, step = geo.panel_geometry(panel)
    horizon = max(8, geo.canvas_row(0.55, panel))
    rows = []
    for y in range(h):
        row = bytearray()
        if y < horizon:
            t = 0.10 + 0.70 * (y / horizon) ** 1.6
            for x in range(w):
                row.extend(ramp(pal, clamp(t + 0.03 * math.sin(x / w * 3 + ph)), True, x, y))
        else:
            t = 0.05 + 0.22 * (1.0 - (y - horizon) / max(1, h - horizon))
            for x in range(w):
                row.extend(ramp(pal, t, True, x, y))
        rows.append(row)
    scx = int(w * (0.5 + 0.12 * math.sin(ph)))
    sr = int(min(w, h) * 0.30)
    scy = horizon - sr // 2
    for y in range(max(0, scy - sr), min(h, scy + sr + 1)):
        for x in range(max(0, scx - sr), min(w, scx + sr + 1)):
            d2 = ((x - scx) / sr) ** 2 + ((y - scy) / sr) ** 2
            if d2 > 1.0:
                continue
            if y > scy and ((y - scy) // max(1, sr // 8)) % 2 == 0:
                continue
            rows[y][x * 3 : x * 3 + 3] = bytes(ramp(pal, 0.72 + 0.28 * (1.0 - d2)))
    hc = 0.55 * geo.canvas_h
    for k in range(1, 13):
        yc = hc + int((geo.canvas_h - hc) * (k / 12.0) ** 2)
        y = int((yc - oy) / step)
        if 0 <= y < h:
            for x in range(w):
                rows[y][x * 3 : x * 3 + 3] = bytes(ramp(pal, 0.82))
    for y in range(max(0, int((hc - oy) / step)), h):
        dist = oy + y * step - hc + 1.0
        for x in range(w):
            xw = (ox + x * step - geo.canvas_w / 2) / dist
            if abs(math.sin(xw * 40.0 + ph * 0.2)) < 0.10:
                rows[y][x * 3 : x * 3 + 3] = bytes(ramp(pal, 0.88))
    return rows


TECH = {
    "copper": t_copper,
    "raster": t_raster,
    "plasma": t_plasma,
    "fire": t_fire,
    "starfield": t_starfield,
    "tunnel": t_tunnel,
    "rotozoom": t_rotozoom,
    "twister": t_twister,
    "glenz": t_glenz,
    "boing": t_boing,
    "metaballs": t_metaballs,
    "xor": t_xor,
    "mandelbrot": t_mandelbrot,
    "mode7": t_mode7,
    "petscii": t_petscii,
    "vectors": t_vectors,
    "vu": t_vu,
    "palette": t_palette,
    "zx": t_zx_clash,
    "copper_sky": t_copper_sky,
}

PRESETS = (
    ("01-copper", "Медь", "copper", COPPER),
    ("02-raster", "Растровые полосы", "raster", C64),
    ("03-plasma", "Плазма", "plasma", AMIGA32),
    ("04-fire", "Огонь", "fire", FIRE),
    ("05-starfield", "Звёздное поле", "starfield", ICE),
    ("06-tunnel", "Туннель", "tunnel", ICE),
    ("07-rotozoom", "Ротозум", "rotozoom", AMIGA32),
    ("08-twister", "Вихрь", "twister", SYNTH),
    ("09-glenz", "Гленц", "glenz", EGA),
    ("10-boing", "Бойнг", "boing", C64),
    ("11-metaballs", "Метасферы", "metaballs", FIRE),
    ("12-xor", "Исключающее ИЛИ", "xor", GRAY4),
    ("13-mandelbrot", "Мандельброт", "mandelbrot", AMIGA32),
    ("14-mode7", "Режим 7", "mode7", SYNTH),
    ("15-petscii", "PETSCII", "petscii", C64),
    ("16-vectors", "Векторы", "vectors", ICE),
    ("17-vu", "Индикатор уровня", "vu", EGA),
    ("18-palette", "Лестница палитры", "palette", GB),
    ("19-zx-clash", "Стычка на ZX", "zx", ZX),
    ("20-copper-sky", "Медное небо", "copper_sky", SYNTH),
)

# slug -> (человеческое имя, техника, палитра)
CLASSIC_STYLES: dict[str, tuple[str, str, list]] = {
    slug: (title, tech, pal) for slug, title, tech, pal in PRESETS
}

CLASSIC_TITLES: dict[str, str] = {slug: title for slug, title, _t, _p in PRESETS}


# Утверждённая таблица задачи 8 (docs/superpowers/tables/2026-11-18-accent-roles.json),
# ключи — индексы во встроенном списке. 02-raster здесь нет по слову пользователя на
# утверждённую таблицу: его чернила — перестановка по всему списку
# (`pal[order[(b + shift) % len(order)]]`), поэтому подмена одного индекса даёт не
# точечный акцент, а переокрашивание полос там, куда перестановка их занесёт.
ACCENT_ROLES: dict[str, dict[int, str]] = {
    "09-glenz": {15: "accent"},
    "15-petscii": {14: "accent", 0: "bg"},
    "17-vu": {15: "accent", 8: "muted"},
    "18-palette": {3: "accent"},
    "19-zx-clash": {0: "bg"},
}


def ink_palette(pal: list, variant, slug: str) -> list:
    """Чернила объявленного пресета берутся из варианта палитры.

    Длина и порядок списка не меняются: `ramp()` интерполирует по индексу,
    поэтому перестановка или доводка размера перекрасила бы весь кадр.
    """
    roles = ACCENT_ROLES.get(slug)
    if variant is None or not roles:
        return list(pal)
    out = list(pal)
    for idx, token in roles.items():
        out[idx] = variant.rgb(token)
    return out


# --------------------------------------------------------------------------
# Сборка через Pillow


def _rows_to_image(rows, w: int, h: int) -> Image.Image:
    return Image.frombytes("RGB", (w, h), b"".join(bytes(r) for r in rows))


def _scanlines(im: Image.Image) -> Image.Image:
    """Каждая третья строка темнее — CRT-строчный кадр, как в upstream."""
    w, h = im.size
    dark = im.point(lambda v: min(255, int(v * 0.92)))
    mask = Image.new("L", (1, h))
    for y in range(h):
        mask.putpixel((0, y), 255 if y % 3 == 0 else 0)
    mask = mask.resize((w, h), Image.Resampling.NEAREST)
    return Image.composite(dark, im, mask)


def compose(tiles, geo: Geometry, scanlines: bool = True) -> Image.Image:
    """Низкие буферы увеличиваются в свои канвас-прямоугольники, остальное — чёрный.

    Чёрный вне панелей — это не недоработка: достройки поля нет (§10 спеки), а
    прежнее «растянуть левую панель на всю высоту» на живом столе рисовало
    картинку там, где экрана нет.
    """
    canvas = Image.new("RGB", (geo.canvas_w, geo.canvas_h), (0, 0, 0))
    for i, rows in enumerate(tiles):
        p = geo.panels[i]
        im = _rows_to_image(rows, *p.low).resize((p.w, p.h), Image.Resampling.NEAREST)
        if p.y > 0:
            # полоса над панелью (вне экрана): затухание от фона панели в чёрный
            first = im.crop((0, 0, min(32, im.width), 1)).tobytes()
            n = max(1, len(first) // 3)
            avg = tuple(sum(first[k * 3 + c] for k in range(n)) // n for c in range(3))
            buf = bytearray()
            for y in range(p.y):
                f = 1.0 - y / max(1, p.y - 1)
                buf += bytes(int(c * f) for c in avg) * p.w
            canvas.paste(Image.frombytes("RGB", (p.w, p.y), bytes(buf)), (p.x, 0))
        canvas.paste(im, (p.x, p.y))
    if scanlines:
        canvas = _scanlines(canvas)
    return canvas


def render_classic(
    slug: str,
    seed: int,
    out_path: Path,
    layout=None,
    scanlines: bool = True,
    variant=None,
) -> dict:
    if slug not in CLASSIC_STYLES:
        raise ValueError(f"неизвестный классический пресет: {slug}")
    from . import wallfit

    layout = layout or wallfit.layout()
    if layout is None or layout.desk is None:
        raise DeskGeometryError(
            "полотно без миллиметров: Layout собран не из wallfit.probe"
        )
    geo = Geometry.from_desk(layout.desk)
    _title, tech, pal = CLASSIC_STYLES[slug]
    if variant is None:
        variant = palettes.get(None)
    pal = ink_palette(pal, variant, slug)
    t0 = time.time()
    tiles = [
        TECH[tech](*geo.low(i), seed, i, pal, geo)
        for i in range(len(geo.panels))
    ]
    im = compose(tiles, geo, scanlines=scanlines)
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    import os
    import tempfile

    fd, tmp_name = tempfile.mkstemp(dir=out_path.parent, prefix=f".{out_path.stem}.", suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp_name)
    info = PngImagePlugin.PngInfo()
    info.add_text("wallgen.style", slug)
    info.add_text("wallgen.mode", "classic")
    info.add_text("wallgen.seed", str(seed))
    info.add_text("wallgen.canvas", f"{geo.canvas_w}x{geo.canvas_h}")
    info.add_text("wallgen.palette", variant.title)
    try:
        im.save(tmp, "PNG", compress_level=6, pnginfo=info)
        os.replace(tmp, out_path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    from .engine import measure

    metrics = measure(im, layout).as_dict()
    return {
        "path": str(out_path),
        "style": slug,
        "mode": "classic",
        "seed": seed,
        "width": geo.canvas_w,
        "height": geo.canvas_h,
        "elapsed": round(time.time() - t0, 3),
        "size": out_path.stat().st_size,
        "palette": variant.title,
        "metrics": metrics,
        "metrics_before": metrics,
        "comforted": False,
        "intensity": 1.0,
    }
