"""Процедурный рендер обоев: спокойные современные стили.

Рендер считается в Python-стандартной библиотеке на сетке 1/8 полотна,
финальное сглаживание и PNG-кодирование — Pillow (уже есть в системе).
Никаких сетей, моделей и GPU.
"""

from __future__ import annotations

import math
import random
import re
import subprocess
import time
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat, PngImagePlugin

TAU = 2.0 * math.pi
COARSE_DIV = 8

# Токены палитры (по умолчанию V1 «Lmintai»; см. palette.json и palettes.py).
BG = (15, 17, 21)
SURFACE = (23, 26, 33)
LINE = (35, 40, 51)
TEXT = (230, 232, 235)
MUTED = (154, 164, 178)
ACCENT = (76, 195, 138)
ACCENT2 = (111, 215, 161)
WARN = (224, 179, 65)
LINK = (124, 179, 255)


def clamp01(v: float) -> float:
    return 0.0 if v < 0.0 else 1.0 if v > 1.0 else v


def mix(a, b, t: float):
    t = clamp01(t)
    return (
        int(a[0] + (b[0] - a[0]) * t),
        int(a[1] + (b[1] - a[1]) * t),
        int(a[2] + (b[2] - a[2]) * t),
    )


def scale(c, k: float):
    return (
        max(0, min(255, int(c[0] * k))),
        max(0, min(255, int(c[1] * k))),
        max(0, min(255, int(c[2] * k))),
    )


def add(a, b, k: float = 1.0):
    return (
        max(0, min(255, int(a[0] + b[0] * k))),
        max(0, min(255, int(a[1] + b[1] * k))),
        max(0, min(255, int(a[2] + b[2] * k))),
    )


def gradient(stops, n: int = 256):
    """LUT градиента: stops = [(pos, (r,g,b)), ...] по возрастанию pos."""
    out = []
    for i in range(n):
        t = i / (n - 1)
        lo, hi = stops[0], stops[-1]
        for j in range(len(stops) - 1):
            if stops[j][0] <= t <= stops[j + 1][0]:
                lo, hi = stops[j], stops[j + 1]
                break
        span = hi[0] - lo[0] or 1.0
        out.append(mix(lo[1], hi[1], (t - lo[0]) / span))
    return out


# --------------------------------------------------------------------------
# Шум


def _hash(ix: int, iy: int, seed: int) -> float:
    h = (ix * 374761393 + iy * 668265263 + seed * 1442695041) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFFFF) / 4294967295.0


def value_noise(x: float, y: float, seed: int) -> float:
    ix, iy = math.floor(x), math.floor(y)
    fx, fy = x - ix, y - iy
    u = fx * fx * (3.0 - 2.0 * fx)
    v = fy * fy * (3.0 - 2.0 * fy)
    a = _hash(ix, iy, seed)
    b = _hash(ix + 1, iy, seed)
    c = _hash(ix, iy + 1, seed)
    d = _hash(ix + 1, iy + 1, seed)
    return (a * (1.0 - u) + b * u) * (1.0 - v) + (c * (1.0 - u) + d * u) * v


def fbm(x: float, y: float, seed: int, octaves: int = 4) -> float:
    total = 0.0
    amp = 1.0
    norm = 0.0
    fx, fy = x, y
    for i in range(octaves):
        total += amp * value_noise(fx, fy, seed + i * 1013)
        norm += amp
        amp *= 0.5
        fx *= 2.0
        fy *= 2.0
    return total / norm


def fbm_grid(w: int, h: int, seed: int, octaves: int, sx: float, sy: float) -> list[float]:
    """fBm по сетке w×h. Решётка хэша кэшируется на октаву — в разы быстрее поклеточного fbm."""
    total = [0.0] * (w * h)
    norm = 0.0
    amp = 1.0
    fx, fy = sx, sy
    for i in range(octaves):
        ix_max = int(math.ceil(fx)) + 2
        iy_max = int(math.ceil(fy)) + 2
        lw = ix_max + 1
        lat = [_hash(x, y, seed + i * 1013) for y in range(iy_max + 1) for x in range(lw)]
        for py in range(h):
            gy = (py / max(1, h - 1)) * fy
            iy = int(gy)
            t = gy - iy
            vv = t * t * (3.0 - 2.0 * t)
            r0 = iy * lw
            r1 = r0 + lw
            off = py * w
            for px in range(w):
                gx = (px / max(1, w - 1)) * fx
                ix = int(gx)
                t = gx - ix
                uu = t * t * (3.0 - 2.0 * t)
                a = lat[r0 + ix]
                b = lat[r0 + ix + 1]
                c = lat[r1 + ix]
                d = lat[r1 + ix + 1]
                total[off + px] += amp * (
                    (a * (1.0 - uu) + b * uu) * (1.0 - vv) + (c * (1.0 - uu) + d * uu) * vv
                )
        norm += amp
        amp *= 0.5
        fx *= 2.0
        fy *= 2.0
    inv = 1.0 / norm
    return [t * inv for t in total]


def smoothstep(a: float, b: float, x: float) -> float:
    if a == b:
        return 1.0 if x >= b else 0.0
    t = clamp01((x - a) / (b - a))
    return t * t * (3.0 - 2.0 * t)


# --------------------------------------------------------------------------
# Геометрия мониторов


@dataclass(frozen=True)
class Monitor:
    name: str
    x: int
    y: int
    w: int
    h: int
    mm_w: int = 0
    mm_h: int = 0
    bezel_mm: float = 0.0

    @property
    def dpi(self) -> float:
        """Точек на дюйм по физической ширине; 0 — размер неизвестен."""
        if self.mm_w <= 0:
            return 0.0
        return self.w / (self.mm_w / 25.4)


def bezel_for(bezels: dict[str, float], name: str) -> float:
    """Ширина рамки монитора: своя или общая для всех (ключ «*»)."""
    if name in bezels:
        return float(bezels[name])
    return float(bezels.get("*", 0.0))


def panel_mm(w: int, h: int, mm_w: int, mm_h: int) -> tuple[int, int]:
    """Физический размер панели с учётом поворота экрана.

    xrandr отдаёт размер в родной ориентации панели: у повёрнутого Acer 17"
    это 340×270 мм, а режим портретный 1024×1280, и стороны не совпадают
    с режимом. У LCD пиксель квадратный, поэтому если с переставленными
    сторонами масштаб по осям выравнивается — экран повёрнут и стороны
    надо поменять местами.
    """
    if mm_w <= 0 or mm_h <= 0:
        return mm_w, mm_h
    direct = (w / mm_w) * (mm_h / h)
    swapped = (w / mm_h) * (mm_w / h)
    if abs(direct - 1.0) > 0.03 and abs(swapped - 1.0) <= 0.03:
        return mm_h, mm_w
    return mm_w, mm_h


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    monitors: tuple[Monitor, ...]
    bezels: dict[str, float] = field(default_factory=dict)

    @classmethod
    def default(cls) -> "Layout":
        return cls(
            2944,
            1280,
            (
                Monitor("HDMI-0", 0, 0, 1024, 1280, 270, 340),
                Monitor("DP-2", 1024, 200, 1920, 1080, 598, 336),
            ),
        )

    @classmethod
    def detect(cls, bezels: dict[str, float] | None = None) -> "Layout":
        bezels = {str(k): float(v) for k, v in (bezels or {}).items()}
        try:
            out = subprocess.run(
                ["xrandr", "--listmonitors"], capture_output=True, text=True, timeout=5
            ).stdout
        except (OSError, subprocess.SubprocessError):
            return cls.default()
        mon = []
        for line in out.splitlines():
            m = re.search(
                r"(\d+)/(\d+)x(\d+)/(\d+)\+(-?\d+)\+(-?\d+)", line
            )
            if not m:
                continue
            w, mm_w, h, mm_h, x, y = (int(v) for v in m.groups())
            name = line.split()[-1]
            mm_w, mm_h = panel_mm(w, h, mm_w, mm_h)
            mon.append(
                Monitor(name, x, y, w, h, mm_w, mm_h, bezel_for(bezels, name))
            )
        if not mon:
            return cls.default()
        x0 = min(m.x for m in mon)
        y0 = min(m.y for m in mon)
        x1 = max(m.x + m.w for m in mon)
        y1 = max(m.y + m.h for m in mon)
        shifted = tuple(
            Monitor(m.name, m.x - x0, m.y - y0, m.w, m.h, m.mm_w, m.mm_h, m.bezel_mm)
            for m in mon
        )
        return cls(x1 - x0, y1 - y0, shifted, bezels)

    @property
    def aspect(self) -> float:
        return self.width / max(1, self.height)

    @property
    def icon_zone(self):
        # иконки Cinnamon живут в левом верхнем углу левого монитора
        left = min(self.monitors, key=lambda m: m.x)
        return (
            left.x,
            left.y,
            max(1, left.w),
            max(1, min(left.h, int(self.height * 0.42))),
        )

    def as_dict(self):
        return {
            "width": self.width,
            "height": self.height,
            "monitors": [m.__dict__ for m in self.monitors],
            "bezels": dict(self.bezels),
        }


@dataclass(frozen=True)
class DeskPanel:
    """Панель монитора: физический прямоугольник в мм и её срез на канвасе."""

    monitor: Monitor
    left_mm: float
    top_mm: float
    width_mm: float
    height_mm: float
    canvas_x: int
    canvas_y: int
    canvas_w: int
    canvas_h: int

    @property
    def px_per_mm_x(self) -> float:
        return self.canvas_w / max(1e-6, self.width_mm)

    @property
    def px_per_mm_y(self) -> float:
        return self.canvas_h / max(1e-6, self.height_mm)


@dataclass(frozen=True)
class Desk:
    """Раскладка рабочего стола в миллиметрах — в этих размерах пишется картинка."""

    panels: tuple[DeskPanel, ...]
    left_mm: float
    top_mm: float
    width_mm: float
    height_mm: float

    @property
    def aspect(self) -> float:
        return self.width_mm / max(1e-6, self.height_mm)


def desk_geometry(layout: Layout) -> Desk | None:
    """Физическая раскладка мониторов: панели в мм, корпуса стоят вплотную.

    Мониторы выстроены по порядку канвы, между корпусами — рамки: у первого
    справа и у второго слева, вместе они и есть зазор между видимыми картинками.
    Вертикаль берётся из совпадения краёв: у нижневыровненных мониторов нижние
    края канвы совпадают, значит совпадают и нижние края панелей.
    None — физические размеры неизвестны, тогда картинка строится в пикселях.
    """
    mons = sorted(layout.monitors, key=lambda m: (m.x, m.y))
    if not mons or any(m.mm_w <= 0 or m.mm_h <= 0 for m in mons):
        return None
    ref = mons[0]
    ref_px_y = ref.h / ref.mm_h
    left = 0.0
    raw: list[list] = []
    for m in mons:
        raw.append([m, left + m.bezel_mm, 0.0, float(m.mm_w), float(m.mm_h)])
        left += m.mm_w + 2 * m.bezel_mm
    for p in raw[1:]:
        m = p[0]
        if abs((m.y + m.h) - (ref.y + ref.h)) <= 1:
            p[2] = raw[0][4] - p[4]  # нижние края панелей совпадают
        elif abs(m.y - ref.y) <= 1:
            p[2] = raw[0][2]  # верхние края панелей совпадают
        else:
            p[2] = raw[0][2] + (m.y - ref.y) / ref_px_y
    panels = tuple(
        DeskPanel(p[0], p[1], p[2], p[3], p[4], p[0].x, p[0].y, p[0].w, p[0].h)
        for p in raw
    )
    left_mm = min(p.left_mm for p in panels)
    right_mm = max(p.left_mm + p.width_mm for p in panels)
    top_mm = min(p.top_mm for p in panels)
    bottom_mm = max(p.top_mm + p.height_mm for p in panels)
    return Desk(panels, left_mm, top_mm, right_mm - left_mm, bottom_mm - top_mm)


def coarse_size(layout: Layout):
    return max(1, layout.width // COARSE_DIV), max(1, layout.height // COARSE_DIV)


# --------------------------------------------------------------------------
# Палитры фона


def _bg_luts():
    """Фоновые градиенты — тоже от палитры, иначе фон не совпадёт с акцентом."""
    deep = scale(BG, 0.45)
    return {
        "aurora": gradient([(0.0, deep), (0.55, mix(BG, ACCENT, 0.08)), (1.0, scale(BG, 0.42))]),
        "dusk": gradient(
            [(0.0, scale(BG, 0.38)), (0.55, mix(BG, ACCENT2, 0.06)), (1.0, mix(BG, ACCENT2, 0.12))]
        ),
        "contour": gradient([(0.0, deep), (0.55, mix(BG, ACCENT, 0.10)), (1.0, scale(BG, 0.45))]),
        "tunnel": gradient([(0.0, deep), (0.55, mix(BG, ACCENT, 0.07)), (1.0, scale(BG, 0.42))]),
        "sky": gradient(
            [(0.0, scale(BG, 0.42)), (0.65, mix(BG, ACCENT2, 0.14)), (1.0, mix(BG, ACCENT2, 0.24))]
        ),
    }


def _accent_ramp():
    """Градиент авроры строится от акцента — меняется вместе с палитрой."""
    return [
        (0.0, mix(BG, ACCENT, 0.18)),
        (0.45, mix(BG, ACCENT, 0.42)),
        (0.80, mix(BG, ACCENT, 0.72)),
        (1.0, ACCENT2),
    ]


_BG = _bg_luts()
_AURORA = gradient(_accent_ramp(), 128)
CONTOUR_LINE = mix(ACCENT, TEXT, 0.18)
CONTOUR_GLOW = mix(ACCENT, BG, 0.30)


def apply_palette(tokens: dict) -> None:
    """Переключает акцент движка на выбранный вариант палитры."""
    global BG, SURFACE, LINE, TEXT, MUTED, ACCENT, ACCENT2, WARN, LINK
    global _BG, _AURORA, CONTOUR_LINE, CONTOUR_GLOW

    def rgb(name: str, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
        value = tokens.get(name)
        if not value:
            return fallback
        value = value.lstrip("#")
        if len(value) == 3:
            value = "".join(c * 2 for c in value)
        try:
            return tuple(int(value[i : i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
        except ValueError:
            return fallback

    BG = rgb("bg", BG)
    SURFACE = rgb("surface", SURFACE)
    LINE = rgb("line", LINE)
    TEXT = rgb("text", TEXT)
    MUTED = rgb("muted", MUTED)
    ACCENT = rgb("accent", ACCENT)
    ACCENT2 = rgb("accent2", ACCENT2)
    WARN = rgb("warn", WARN)
    LINK = rgb("link", LINK)

    _BG = _bg_luts()
    _AURORA = gradient(_accent_ramp(), 128)
    CONTOUR_LINE = mix(ACCENT, TEXT, 0.18)
    CONTOUR_GLOW = mix(ACCENT, BG, 0.30)


def style_aurora(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    bg = _BG["aurora"]
    cols = []
    for x in range(w):
        u = x / max(1, w - 1)
        n1 = fbm(u * 1.7, 0.0, seed + 11, 3)
        n2 = fbm(u * 1.3, 5.0, seed + 23, 3)
        n3 = fbm(u * 2.1, 9.0, seed + 37, 3)
        c1 = 0.31 + 0.10 * (n1 - 0.5) * 2.0 + 0.022 * math.sin(u * TAU * 1.5 + (seed % 17) * 0.1)
        c2 = 0.50 + 0.13 * (n2 - 0.5) * 2.0 + 0.018 * math.sin(u * TAU * 1.1 + 2.0)
        c3 = 0.69 + 0.085 * (n3 - 0.5) * 2.0
        stri = fbm(u * 9.0, 2.0, seed + 51, 2)
        cols.append((c1, c2, c3, stri))

    vig_x = [1.0 - 0.18 * ((x / max(1, w - 1) - 0.5) * 1.35) ** 2 for x in range(w)]
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        base = bg[int(v * 255)]
        vig_y = 1.0 - 0.16 * ((v - 0.5) * 1.05) ** 2
        row = bytearray()
        for x in range(w):
            c1, c2, c3, stri = cols[x]
            a1 = math.exp(-0.5 * ((v - c1) / 0.042) ** 2)
            a2 = math.exp(-0.5 * ((v - c2) / 0.064) ** 2)
            a3 = math.exp(-0.5 * ((v - c3) / 0.048) ** 2)
            a = (0.46 * a1 + 0.30 * a2 + 0.36 * a3) * (0.80 + 0.32 * stri) * k
            a = min(0.55, a)
            col = _AURORA[int(clamp01(a / 0.55) * 127)]
            f = vig_x[x] * vig_y
            row.append(max(0, min(255, int(base[0] * f + (col[0] - base[0]) * a))))
            row.append(max(0, min(255, int(base[1] * f + (col[1] - base[1]) * a))))
            row.append(max(0, min(255, int(base[2] * f + (col[2] - base[2]) * a))))
        out += row
    return bytes(out)


def style_deepfield(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    aspect = layout.aspect
    cx, cy = 0.62, 0.44
    neb_g = fbm_grid(w, h, seed + 5, 4, 3.4, 3.4)
    neb2_g = fbm_grid(w, h, seed + 71, 3, 9.0, 9.0)
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        row = bytearray()
        off = y * w
        for x in range(w):
            u = x / max(1, w - 1)
            dx = (u - cx) * aspect * 0.55
            dy = v - cy
            r = math.hypot(dx, dy)
            glow = math.exp(-r * 2.2)
            base = mix(scale(BG, 0.30), mix(BG, ACCENT2, 0.12), glow * 0.9)
            neb = neb_g[off + x]
            neb2 = neb2_g[off + x]
            ridge = 1.0 - abs(2.0 * neb - 1.0)
            n = max(0.0, ridge - 0.55) * (0.45 + 0.8 * neb2)
            band = math.exp(-0.5 * ((v - (0.30 + 0.24 * u)) / 0.11) ** 2)
            col = add(base, mix(BG, ACCENT2, 0.55), n * 0.72 * k)
            col = add(col, mix(BG, ACCENT2, 0.38), band * 0.22 * k)
            col = add(col, mix(BG, ACCENT2, 0.22), glow * 0.14 * k)
            row += bytes(col)
        out += row
    return bytes(out)


def style_copperdusk(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    aspect = layout.aspect
    horizon = 0.72
    sun_x = 0.66
    sky = _BG["dusk"]
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        row = bytearray()
        if v < horizon:
            base = sky[int((v / horizon) * 255)]
        else:
            base = scale(BG, 0.60)
        for x in range(w):
            u = x / max(1, w - 1)
            dx = (u - sun_x) * aspect
            dy = v - horizon
            d = math.hypot(dx, dy)
            disk = smoothstep(0.145, 0.085, d)
            halo = math.exp(-0.5 * (d / 0.34) ** 2)
            band = 0.94 + 0.06 * math.cos(d / 0.125 * math.pi * 3.0)
            col = add(base, (214, 138, 72), (0.50 * disk * band + 0.20 * halo) * k)
            col = add(col, (64, 32, 18), halo * 0.12 * k)
            if v > horizon:
                refl = math.exp(-(v - horizon) / 0.16) * math.exp(-0.5 * (dx / 0.32) ** 2)
                col = add(col, (176, 108, 56), refl * 0.13 * k)
            line = math.exp(-0.5 * ((v - horizon) / 0.0024) ** 2) * math.exp(
                -0.5 * (dx / 0.85) ** 2
            )
            col = add(col, (74, 42, 22), line * 0.40 * k)
            row += bytes(col)
        out += row
    return bytes(out)


def contour_field(w: int, h: int, seed: int, layout: Layout) -> bytearray:
    f1 = fbm_grid(w, h, seed + 3, 4, 2.2, 2.2)
    f2 = fbm_grid(w, h, seed + 17, 3, 5.4, 5.4)
    return bytearray(
        max(0, min(255, int((0.62 * f1[i] + 0.38 * f2[i]) * 255))) for i in range(w * h)
    )


def contour_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Топография: поле апскейлится, из него получаются тонкие линии контуров."""
    wc, hc = coarse_size(layout)
    field = Image.frombytes("L", (wc, hc), bytes(contour_field(wc, hc, seed, layout))).resize(
        (layout.width, layout.height), Image.Resampling.BICUBIC
    )
    levels = 9
    # фаза полосы: frac(field * levels), вычисляется таблицей значений
    phase = field.point([(v * levels) & 0xFF for v in range(256)])
    dist = ImageChops.difference(phase, Image.new("L", field.size, 128))
    lines = dist.point([255 if v >= 126 else 0 for v in range(256)])
    glow = lines.filter(ImageFilter.GaussianBlur(2.4)).point([int(v * 0.22 * k) for v in range(256)])

    band_lut = [min(255, (v * levels) // 256 * (256 // levels)) for v in range(256)]
    banded = field.point(band_lut)

    def step_color(v: int):
        b = min(levels - 1, v * (levels - 1) // 255)
        return mix(scale(BG, 0.50), mix(BG, ACCENT, 0.22), b / (levels - 1))

    table = [step_color(v) for v in range(256)]
    base = Image.merge(
        "RGB", [banded.point([table[v][c] for v in range(256)]) for c in range(3)]
    ).convert("RGBA")

    def tint(mask, color):
        solid = Image.new("RGBA", mask.size, color + (255,))
        return Image.composite(solid, Image.new("RGBA", mask.size, (0, 0, 0, 0)), mask)

    # яркость линии — единственный рычаг интенсивности: гасим её, а не размываем картинку
    line_col = scale(CONTOUR_LINE, 0.72 * k)
    out = Image.alpha_composite(base, tint(glow, CONTOUR_GLOW))
    out = Image.alpha_composite(out, tint(lines, line_col))
    return out.convert("RGB")


def orbit_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Орбиты: тонкие эллиптические дуги вокруг мягкого свечения."""
    wc, hc = coarse_size(layout)
    cx, cy = 0.62, 0.42
    buf = bytearray()
    for y in range(hc):
        v = y / max(1, hc - 1)
        for x in range(wc):
            u = x / max(1, wc - 1)
            dx = (u - cx) * layout.aspect * 0.55
            dy = v - cy
            r = math.hypot(dx, dy)
            glow = math.exp(-r * 2.4)
            buf += bytes(mix(scale(BG, 0.40), mix(BG, ACCENT, 0.18), glow * 0.95 * k))
    im = Image.frombytes("RGB", (wc, hc), bytes(buf)).resize(
        (layout.width, layout.height), Image.Resampling.BICUBIC
    )

    W, H = im.size
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rng = random.Random(seed ^ 0x0A5)
    ccx, ccy = int(W * cx), int(H * cy)
    unit = min(W, H)
    for i in range(15):
        rx = int(unit * (0.12 + 0.062 * i + 0.025 * rng.random()))
        ry = int(rx * (0.26 + 0.22 * rng.random()))
        rot = rng.uniform(-0.45, 0.45) + (0.16 if i % 3 == 0 else 0.0)
        ox = int(rng.uniform(-0.05, 0.05) * W)
        oy = int(rng.uniform(-0.045, 0.045) * H)
        start = rng.uniform(0.0, TAU)
        span = rng.uniform(2.4, 5.8)
        pts = []
        for s in range(150):
            a = start + span * s / 149.0
            px = rx * math.cos(a)
            py = ry * math.sin(a)
            pts.append(
                (
                    ccx + ox + px * math.cos(rot) - py * math.sin(rot),
                    ccy + oy + px * math.sin(rot) + py * math.cos(rot),
                )
            )
        d.line(pts, fill=mix(ACCENT, TEXT, 0.45) + (int(rng.uniform(70, 130) * k),), width=1)
    d.ellipse((ccx - 2, ccy - 2, ccx + 2, ccy + 2), fill=mix(ACCENT, TEXT, 0.70) + (int(190 * k),))
    d.ellipse((ccx - 12, ccy - 12, ccx + 12, ccy + 12), fill=ACCENT + (int(34 * k),))
    return Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")


def style_gridhorizon(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    horizon = 0.58
    sky = _BG["sky"]
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        row = bytearray()
        for x in range(w):
            u = x / max(1, w - 1)
            if v < horizon:
                base = sky[int((v / horizon) * 255)]
                base = add(base, mix(BG, ACCENT, 0.30), math.exp(-0.5 * ((v - horizon) / 0.06) ** 2) * 0.22 * k)
            else:
                base = scale(BG, 0.55)
                base = add(base, mix(BG, ACCENT, 0.18), math.exp(-(v - horizon) / 0.25) * 0.6 * k)
            dx = (u - 0.58) * layout.aspect * 0.55
            base = add(base, mix(BG, ACCENT, 0.55), math.exp(-0.5 * (dx / 0.30) ** 2) * 0.14 * k)
            row += bytes(base)
        out += row
    return bytes(out)


# --------------------------------------------------------------------------
# Детализация в полном разрешении


def _detail_stars(im: Image.Image, seed: int, layout: Layout, count=300, max_y=None, peak=72, k=1.0):
    W, H = im.size
    rng = random.Random(seed ^ 0x5EED)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    done = 0
    guard = 0
    while done < count and guard < count * 20:
        guard += 1
        x, y = rng.randrange(W), rng.randrange(H)
        if max_y is not None and y >= max_y:
            continue
        b = rng.randint(14, peak)
        a = rng.randint(38, 150)
        tint = (int(150 + b * 0.45), int(176 + b * 0.35), int(188 + b * 0.30), int(a * k))
        d.point((x, y), fill=tint)
        if b > peak * 0.72:
            d.ellipse((x - 1, y - 1, x + 1, y + 1), fill=tint[:3] + (int(a * 0.30 * k),))
        done += 1
    return Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")


def _detail_grid(im: Image.Image, seed: int, layout: Layout, k: float = 1.0):
    W, H = im.size
    horizon = int(H * 0.58)
    vpx = int(W * 0.58)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.line([(0, horizon), (W, horizon)], fill=(76, 195, 138, int(46 * k)), width=2)
    for kk in range(-16, 17):
        xb = vpx + int(kk * W * 0.075)
        alpha = int((72 - min(28, abs(kk) * 1.8)) * k)
        d.line([(vpx, horizon), (xb, H)], fill=(72, 150, 120, max(16, alpha)), width=1)
    for i in range(1, 24):
        t = (i / 23.0) ** 2.1
        y = horizon + int((H - horizon) * t)
        alpha = int((84 * (1.0 - t) + 18) * k)
        d.line([(0, y), (W, y)], fill=(72, 150, 120, max(14, alpha)), width=1)
    return Image.alpha_composite(im.convert("RGBA"), overlay).convert("RGB")


def _detail_stars_dusk(im: Image.Image, seed: int, layout: Layout, k: float = 1.0):
    return _detail_stars(im, seed, layout, count=170, max_y=int(im.size[1] * 0.72), peak=54, k=k)


def _detail_deepfield(im: Image.Image, seed: int, layout: Layout, k: float = 1.0):
    return _detail_stars(im, seed, layout, count=760, peak=104, k=k)


def _detail_grid_stars(im: Image.Image, seed: int, layout: Layout, k: float = 1.0):
    im = _detail_stars(im, seed, layout, count=200, max_y=int(im.size[1] * 0.56), peak=58, k=k)
    return _detail_grid(im, seed, layout, k=k)


# --------------------------------------------------------------------------
# Реестр и метрики


@dataclass(frozen=True)
class Style:
    slug: str
    title: str
    note: str
    field: Callable | None = None
    detail: Callable | None = None
    pipeline: Callable | None = None


STYLES: dict[str, Style] = {
    "aurora": Style("aurora", "Aurora", "мягкие полярные ленты", style_aurora),
    "deepfield": Style(
        "deepfield", "Deep Field", "тихое звёздное поле", style_deepfield, _detail_deepfield
    ),
    "copperdusk": Style(
        "copperdusk", "Copper Dusk", "тёплый закат без неона", style_copperdusk, _detail_stars_dusk
    ),
    "contour": Style("contour", "Contour", "топографические линии", pipeline=contour_pipeline),
    "orbit": Style("orbit", "Orbit", "тонкие орбиты вокруг свечения", pipeline=orbit_pipeline),
    "gridhorizon": Style(
        "gridhorizon", "Grid Horizon", "перспективная сетка", style_gridhorizon, _detail_grid_stars
    ),
}


COMFORT_LIMITS = {
    "mean_max": 40.0,
    "stdev_max": 20.0,
    "p95_max": 108.0,
    "p99_max": 140.0,
    "max_max": 205.0,
    "edge_max": 9.0,
    "icon_stdev_max": 19.0,
}


@dataclass
class Metrics:
    mean: float
    stdev: float
    p95: float
    p99: float
    max: float
    edge: float
    icon_mean: float
    icon_stdev: float

    def as_dict(self):
        return {
            "mean": round(self.mean, 2),
            "stdev": round(self.stdev, 2),
            "p95": round(self.p95, 2),
            "p99": round(self.p99, 2),
            "max": round(self.max, 2),
            "edge": round(self.edge, 2),
            "icon_mean": round(self.icon_mean, 2),
            "icon_stdev": round(self.icon_stdev, 2),
        }

    def within(self, limits=None) -> bool:
        lim = limits or COMFORT_LIMITS
        return (
            self.mean <= lim["mean_max"]
            and self.stdev <= lim["stdev_max"]
            and self.p95 <= lim["p95_max"]
            and self.p99 <= lim["p99_max"]
            and self.max <= lim["max_max"]
            and self.edge <= lim["edge_max"]
            and self.icon_stdev <= lim["icon_stdev_max"]
        )


def _lum_stats(im: Image.Image):
    small = im.resize((368, 160), Image.Resampling.BILINEAR)
    raw = small.tobytes()
    lum = [
        0.2126 * raw[i] + 0.7152 * raw[i + 1] + 0.0722 * raw[i + 2]
        for i in range(0, len(raw), 3)
    ]
    n = len(lum)
    mean = sum(lum) / n
    var = sum((v - mean) ** 2 for v in lum) / n
    s = sorted(lum)
    return mean, math.sqrt(var), s[int(n * 0.95)], s[int(n * 0.99)], s[-1], small


def measure(im: Image.Image, layout: Layout) -> Metrics:
    mean, stdev, p95, p99, peak, small = _lum_stats(im)
    edge = ImageStat.Stat(small.convert("L").filter(ImageFilter.FIND_EDGES)).mean[0]
    x, y, w, h = layout.icon_zone
    icon = im.crop((x, y, x + w, y + h)).resize((184, 80), Image.Resampling.BILINEAR)
    iraw = icon.tobytes()
    ilum = [
        0.2126 * iraw[i] + 0.7152 * iraw[i + 1] + 0.0722 * iraw[i + 2]
        for i in range(0, len(iraw), 3)
    ]
    imean = sum(ilum) / len(ilum)
    ivar = sum((v - imean) ** 2 for v in ilum) / len(ilum)
    return Metrics(mean, stdev, p95, p99, peak, edge, imean, math.sqrt(ivar))


@dataclass
class RenderResult:
    path: Path
    style: str
    seed: int
    width: int
    height: int
    elapsed: float
    metrics: dict
    metrics_before: dict
    comforted: bool
    size: int
    intensity: float

    def as_dict(self):
        return {
            "path": str(self.path),
            "style": self.style,
            "seed": self.seed,
            "width": self.width,
            "height": self.height,
            "elapsed": round(self.elapsed, 3),
            "size": self.size,
            "comforted": self.comforted,
            "intensity": self.intensity,
            "metrics": self.metrics,
            "metrics_before": self.metrics_before,
        }


def seed_for(style: str, base_seed: int | None = None) -> int:
    if base_seed is not None:
        return int(base_seed) & 0xFFFFFFFF
    mixv = zlib.crc32(style.encode("utf-8")) & 0xFFFFFFFF
    return (random.SystemRandom().getrandbits(32) ^ mixv) & 0xFFFFFFFF


def _render_at(style: Style, seed: int, layout: Layout, k: float) -> Image.Image:
    if style.pipeline:
        return style.pipeline(seed, layout, k)
    wc, hc = coarse_size(layout)
    field = style.field(wc, hc, seed, layout, k)
    if len(field) != wc * hc * 3:
        raise ValueError("неверный размер поля")
    im = Image.frombytes("RGB", (wc, hc), field).resize(
        (layout.width, layout.height), Image.Resampling.BICUBIC
    )
    if style.detail:
        im = style.detail(im, seed, layout, k)
    return im


DESK_PIXEL_BUDGET = 1.4  # во сколько раз картинка стола может быть тяжелее канвы


def desk_scale(desk: Desk, layout: Layout) -> float:
    """Пикселей на миллиметр для картинки стола.

    Берём столько, сколько нужно мониторам, чтобы панель не растягивалась,
    но не больше бюджета по памяти.
    """
    need = max(max(p.px_per_mm_x, p.px_per_mm_y) for p in desk.panels)
    budget = math.sqrt(
        DESK_PIXEL_BUDGET * layout.width * layout.height
        / max(1e-6, desk.width_mm * desk.height_mm)
    )
    return max(0.5, min(need, budget))


def render_desk(style: Style, seed: int, layout: Layout, desk: Desk, k: float) -> Image.Image:
    """Картинка стола в миллиметрах, разрезанная по панелям мониторов.

    Физическая рамка не закрывает ни одного пикселя экрана: она снаружи.
    Поэтому размер рамок влияет только на зазор между корпусами — сколько
    миллиметров картинки не видно и куда попадают панели друг относительно друга.
    """
    q = desk_scale(desk, layout)
    w = max(1, int(round(desk.width_mm * q)))
    h = max(1, int(round(desk.height_mm * q)))
    desk_layout = Layout(w, h, layout.monitors, layout.bezels)
    picture = _render_at(style, seed, desk_layout, k)

    canvas = Image.new("RGB", (layout.width, layout.height), BG)
    for p in desk.panels:
        x0 = (p.left_mm - desk.left_mm) / desk.width_mm * w
        y0 = (p.top_mm - desk.top_mm) / desk.height_mm * h
        x1 = (p.left_mm + p.width_mm - desk.left_mm) / desk.width_mm * w
        y1 = (p.top_mm + p.height_mm - desk.top_mm) / desk.height_mm * h
        box = (
            max(0, min(w - 1, int(x0))),
            max(0, min(h - 1, int(y0))),
            max(1, min(w, int(round(x1)))),
            max(1, min(h, int(round(y1)))),
        )
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        tile = picture.crop(box).resize((p.canvas_w, p.canvas_h), Image.Resampling.BICUBIC)
        canvas.paste(tile, (p.canvas_x, p.canvas_y))
    return canvas


def render(
    style: str,
    seed: int,
    out_path: Path,
    layout: Layout | None = None,
    comfort: bool = True,
) -> RenderResult:
    if style not in STYLES:
        raise ValueError(f"неизвестный стиль: {style}")
    layout = layout or Layout.detect()
    desk = desk_geometry(layout)
    st = STYLES[style]
    t0 = time.time()

    k = 1.0

    def draw(intensity: float) -> Image.Image:
        if desk is None:
            return _render_at(st, seed, layout, intensity)
        return render_desk(st, seed, layout, desk, intensity)

    im = draw(k)
    before = measure(im, layout)
    adjusted = False
    after = before
    if comfort and not before.within():
        # гасим амплитуду, а не «размазываем» картинку в фоновый цвет
        for cand in (0.78, 0.58, 0.42):
            im = draw(cand)
            after = measure(im, layout)
            k = cand
            if after.within():
                adjusted = True
                break
        if not adjusted:
            im = Image.blend(im, Image.new("RGB", im.size, BG), 0.18)
            after = measure(im, layout)
            adjusted = True

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.stem + ".tmp")
    info = PngImagePlugin.PngInfo()
    info.add_text("wallgen.style", style)
    info.add_text("wallgen.seed", str(seed))
    info.add_text("wallgen.canvas", f"{layout.width}x{layout.height}")
    info.add_text("wallgen.metrics", str(after.as_dict()))
    im.save(tmp, "PNG", compress_level=6, pnginfo=info)
    tmp.replace(out_path)
    return RenderResult(
        path=out_path,
        style=style,
        seed=seed,
        width=layout.width,
        height=layout.height,
        elapsed=time.time() - t0,
        metrics=after.as_dict(),
        metrics_before=before.as_dict(),
        comforted=adjusted,
        size=out_path.stat().st_size,
        intensity=k,
    )


def contact_sheet(paths: list[Path], out_path: Path, cols: int = 3, thumb_w: int = 480):
    thumbs = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        h = max(1, int(thumb_w * im.height / im.width))
        im = im.resize((thumb_w, h), Image.Resampling.LANCZOS)
        thumbs.append((p, im))
    if not thumbs:
        raise ValueError("нет изображений")
    cell_w = max(im.width for _, im in thumbs)
    cell_h = max(im.height for _, im in thumbs) + 26
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell_w, rows * cell_h), (8, 10, 13))
    d = ImageDraw.Draw(sheet)
    for i, (p, im) in enumerate(thumbs):
        x = (i % cols) * cell_w
        y = (i // cols) * cell_h
        sheet.paste(im, (x, y))
        d.text((x + 8, y + im.height + 6), p.name, fill=(190, 196, 206))
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, "PNG", compress_level=9)
    return out_path
