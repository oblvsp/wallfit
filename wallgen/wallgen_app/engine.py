"""Процедурный рендер обоев: спокойные современные стили.

Рендер считается в Python-стандартной библиотеке на сетке 1/8 полотна,
финальное сглаживание и PNG-кодирование — Pillow (уже есть в системе).
Никаких сетей, моделей и GPU.
"""

from __future__ import annotations

import math
import random
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from .wallfit import Desk

from PIL import Image, ImageDraw, ImageFilter, ImageStat, PngImagePlugin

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


def _jc(seed: int, tag: int, amp: float) -> float:
    """Композиционный сдвиг [-amp, +amp) от seed — для констант центров и частот, чтобы seed был виден."""
    return (_hash(tag, tag * 7 + 131, seed) - 0.5) * 2.0 * amp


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
    mm_w: float = 0.0
    mm_h: float = 0.0
    bezel_mm: float = 0.0
    # измеренный верх панели, мм вниз от самой высокой кромки стола; None — не мерили
    top_mm: float | None = None


def bezel_for(bezels: dict[str, float], name: str) -> float:
    """Ширина рамки монитора: своя или общая для всех (ключ «*»)."""
    if name in bezels:
        return float(bezels[name])
    return float(bezels.get("*", 0.0))


@dataclass(frozen=True)
class Layout:
    width: int
    height: int
    monitors: tuple[Monitor, ...]
    desk: "Desk | None" = None         # миллиметры из wallfit probe --json; в python они не считаются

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
            "desk": None if self.desk is None else self.desk.raw,
        }


class DeskGeometryError(ValueError):
    """Измеренные верха есть, но стола из них не получается."""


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
        "dune": gradient([(0.0, scale(BG, 0.74)), (0.5, mix(BG, ACCENT, 0.07)), (1.0, scale(BG, 0.40))]),
        "marble": gradient([(0.0, scale(BG, 0.66)), (1.0, scale(BG, 0.44))]),
        "mist": gradient(
            [(0.0, scale(BG, 0.52)), (0.45, mix(BG, ACCENT2, 0.09)), (1.0, scale(BG, 0.48))]
        ),
        "ripple": gradient([(0.0, scale(BG, 0.58)), (0.5, mix(BG, ACCENT, 0.10)), (1.0, scale(BG, 0.42))]),
        "strata": gradient([(0.0, scale(BG, 0.60)), (1.0, scale(BG, 0.42))]),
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


def apply_palette(tokens: dict) -> None:
    """Переключает акцент движка на выбранный вариант палитры."""
    global BG, SURFACE, LINE, TEXT, MUTED, ACCENT, ACCENT2, WARN, LINK
    global _BG, _AURORA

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


def style_dune(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    """Песчаные гряды: волна с медленным шумом и мягкий свет сверху."""
    base_lut = _BG["dune"]
    wave_base = 0.52 + _jc(seed, 1, 0.10)
    freq = 5.2 + _jc(seed, 2, 1.6)
    ph2 = 1.1 + _jc(seed, 3, 1.4)
    phase = _jc(seed, 4, 2.6)
    light_x = 0.5 + _jc(seed, 5, 0.30)
    cols = []
    for x in range(w):
        u = x / max(1, w - 1)
        n = fbm(u * 1.6, 0.5, seed + 13, 3)
        cols.append(u * freq + phase + (n - 0.5) * 2.2)
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        base = base_lut[int(v * 255)]
        row = bytearray()
        for x in range(w):
            p = cols[x]
            wave = (
                wave_base
                + 0.085 * math.sin(p)
                + 0.050 * math.sin(p * 1.73 + ph2)
                + 0.030 * math.sin(p * 2.90 + 2.4)
            )
            u = x / max(1, w - 1)
            crest = math.exp(-0.5 * ((v - wave) / 0.045) ** 2)
            relief = 0.5 + 0.5 * math.sin((v - wave) * 11.0)
            col = mix(base, mix(BG, ACCENT, 0.42), crest * 0.55 * k)
            col = scale(col, (0.93 + 0.12 * relief * crest) * (1.0 + 0.10 * (u - light_x)))
            row += bytes(col)
        out += row
    return bytes(out)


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
    horizon = 0.58 + _jc(seed, 1, 0.11)
    glow_u = 0.58 + _jc(seed, 2, 0.18)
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
            dx = (u - glow_u) * layout.aspect * 0.55
            base = add(base, mix(BG, ACCENT, 0.55), math.exp(-0.5 * (dx / 0.30) ** 2) * 0.14 * k)
            row += bytes(base)
        out += row
    return bytes(out)


def style_marble(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    """Мрамор: тонкие жилки из гребневого шума."""
    f1 = fbm_grid(w, h, seed + 3, 5, 2.6, 2.6)
    f2 = fbm_grid(w, h, seed + 41, 4, 6.5, 6.5)
    base_lut = _BG["marble"]
    vein_col = mix(ACCENT, TEXT, 0.30)
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        base = base_lut[int(v * 255)]
        row = bytearray()
        off = y * w
        for x in range(w):
            u = x / max(1, w - 1)
            t = f1[off + x] * 3.1 + f2[off + x] * 1.2 + u * 1.4 + v * 0.5
            ridge = 1.0 - abs(2.0 * (t - math.floor(t)) - 1.0)
            vein = smoothstep(0.90, 1.0, ridge)
            soft = smoothstep(0.62, 1.0, ridge)
            col = mix(base, mix(BG, ACCENT, 0.34), soft * 0.26 * k)
            col = mix(col, vein_col, vein * 0.26 * k)
            row += bytes(col)
        out += row
    return bytes(out)


def style_mist(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    """Туман: слоистые полосы дымки поверх тёмного неба."""
    n1 = fbm_grid(w, h, seed + 7, 4, 2.0, 5.0)
    n2 = fbm_grid(w, h, seed + 29, 3, 5.0, 12.0)
    lo = 0.44 + _jc(seed, 1, 0.06) + _jc(seed, 15, 0.04)
    hi = lo + 0.42 + _jc(seed, 2, 0.07) + _jc(seed, 16, 0.05)
    band_freq = 3.0 + _jc(seed, 3, 1.4)
    veil_freq = 7.0 + _jc(seed, 4, 3.5)
    shift1 = int(_jc(seed, 5, 0.12) * w)
    shift2 = int(_jc(seed, 6, 0.18) * w)
    light_x = 0.5 + _jc(seed, 10, 0.20) + _jc(seed, 18, 0.15)
    veil_h = _jc(seed, 11, 1.6) + _jc(seed, 17, 1.4)
    base_lut = _BG["mist"]
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        base = base_lut[int(v * 255)]
        row = bytearray()
        off = y * w
        for x in range(w):
            u = x / max(1, w - 1)
            a = n1[off + (x + shift1) % w]
            b = n2[off + (x + shift2) % w]
            band = smoothstep(lo, hi, a) * (0.55 + 0.45 * math.sin((v * band_freq + b * 1.6) * math.pi))
            veil = 0.5 + 0.5 * math.sin(v * veil_freq + a * 3.0 + u * veil_h)
            col = mix(base, mix(BG, ACCENT, 0.30), band * (0.54 + _jc(seed, 8, 0.10)) * k)
            col = mix(col, mix(BG, ACCENT2, 0.22), veil * (0.19 + _jc(seed, 9, 0.07)) * k)
            col = scale(col, 1.0 + 0.09 * (u - light_x))
            row += bytes(col)
        out += row
    return bytes(out)


def ridge_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Хребет: слоистые гряды с воздушной перспективой."""
    W, H = layout.width, layout.height
    im = _gradient_image(
        [
            (0.0, scale(BG, 0.45 + _jc(seed, 70, 0.10))),
            (0.42 + _jc(seed, 71, 0.08), mix(BG, ACCENT2, 0.10 + _jc(seed, 73, 0.07))),
            (1.0, scale(BG, 0.34 + _jc(seed, 72, 0.08))),
        ],
        W, H,
    )
    layers = 4
    drift = _jc(seed, 5, 0.10) + _jc(seed, 50, 0.06) + _jc(seed, 65, 0.04)
    offsets = tuple(
        o + drift + _jc(seed, 10 + i, 0.08) + _jc(seed, 55 + i, 0.04)
        for i, o in enumerate((0.44, 0.58, 0.72, 0.88))
    )
    amps = tuple(
        a * (1.0 + _jc(seed, 20 + i, 0.22) + _jc(seed, 25 + i, 0.12))
        for i, a in enumerate((0.105, 0.085, 0.065, 0.045))
    )
    for i in range(layers):
        freq = (1.3 + i * 0.9) * (1.0 + _jc(seed, 30 + i, 0.25))
        amp = amps[i] * H
        offs = offsets[i] * H
        pts = []
        for x in range(0, W + 1, 3):
            u = x / max(1, W - 1)
            n = fbm(u * freq, 0.5 + i, seed + 17 * (i + 1), 4)
            ridged = 1.0 - abs(2.0 * n - 1.0)
            pts.append((x, offs + amp * (ridged - 0.5) * 2.0))
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).polygon(pts + [(W, H), (0, H)], fill=255)
        depth = i / (layers - 1)
        body = mix(scale(BG, 0.72), scale(BG, 0.30), depth)
        body = mix(body, mix(BG, ACCENT, 0.26), 0.34 - 0.22 * depth)
        body = scale(body, 1.0 + _jc(seed, 40 + i, 0.12) + _jc(seed, 45 + i, 0.10))
        grad = _gradient_image(
            [(0.0, mix(body, ACCENT2, 0.12)), (0.35, body), (1.0, scale(body, 0.74))], W, H
        )
        im.paste(grad, (0, 0), mask)
        haze = Image.new("L", (W, H), 0)
        band = pts + [(x, y + H * 0.045) for x, y in reversed(pts)]
        ImageDraw.Draw(haze).polygon(band, fill=int(90 * k))
        im.paste(Image.new("RGB", (W, H), mix(BG, ACCENT2, 0.30)), (0, 0), haze)
    return im


def style_ripple(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    """Рябь: концентрические круги от точки на воде."""
    cx = 0.38 + _jc(seed, 1, 0.09)
    cy = 0.46 + _jc(seed, 2, 0.09)
    phase_freq = 26.0 + _jc(seed, 3, 4.5)
    aspect = layout.aspect
    n = fbm_grid(w, h, seed + 9, 3, 4.0, 4.0)
    base_lut = _BG["ripple"]
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        base = base_lut[int(v * 255)]
        row = bytearray()
        off = y * w
        for x in range(w):
            u = x / max(1, w - 1)
            dx = (u - cx) * aspect * 0.55
            dy = v - cy
            r = math.hypot(dx, dy)
            phase = r * phase_freq + n[off + x] * 3.2
            ring = 0.5 + 0.5 * math.sin(phase)
            amp = math.exp(-r * 1.7)
            col = mix(base, mix(BG, ACCENT, 0.34), ring * amp * 0.45 * k)
            col = mix(col, mix(ACCENT, TEXT, 0.25), ring * amp * amp * 0.18 * k)
            row += bytes(col)
        out += row
    return bytes(out)


def style_mesh(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    """Сетка: плавные пятна цвета, перетекающие друг в друга."""
    aspect = layout.aspect
    rng = random.Random(seed ^ 0x4E5)
    blobs = [
        (
            rng.uniform(0.08, 0.92),
            rng.uniform(0.08, 0.92),
            rng.uniform(0.30, 0.75),
            rng.uniform(0.05, 0.20),
        )
        for _ in range(5)
    ]
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        row = bytearray()
        for x in range(w):
            u = x / max(1, w - 1)
            col = scale(BG, 0.52)
            for i, (bx, by, rad, weight) in enumerate(blobs):
                dx = (u - bx) * aspect * 0.55
                dy = v - by
                d2 = (dx * dx + dy * dy) / (rad * rad)
                g = math.exp(-d2)
                if g < 0.002:
                    continue
                tint = ACCENT if i % 2 == 0 else ACCENT2
                col = mix(col, mix(BG, tint, 0.40), g * weight * 2.4 * k)
            row += bytes(col)
        out += row
    return bytes(out)


def style_strata(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    """Страты: осадочные слои с тонкими границами."""
    n = fbm_grid(w, h, seed + 23, 4, 1.6, 4.0)
    layer_freq = 6.0 + _jc(seed, 1, 1.3)
    tone_freq = 2.1 + _jc(seed, 2, 0.55)
    base_lut = _BG["strata"]
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        base = base_lut[int(v * 255)]
        row = bytearray()
        off = y * w
        for x in range(w):
            t = v * layer_freq + n[off + x] * 1.5
            idx = math.floor(t)
            layer = t - idx
            edge = min(layer, 1.0 - layer)
            line = 1.0 - smoothstep(0.0, 0.05, edge)
            tone = 0.5 + 0.5 * math.sin(idx * tone_freq)
            col = mix(base, mix(BG, ACCENT, 0.30), tone * 0.38)
            col = mix(col, mix(ACCENT, TEXT, 0.40), line * 0.12 * k)
            row += bytes(col)
        out += row
    return bytes(out)


def style_topo(w: int, h: int, seed: int, layout: Layout, k: float = 1.0) -> bytes:
    """Топо: изогимы — линии рельефа по fBm-шуму."""
    levels = 8.0 + _jc(seed, 1, 2.0)
    warp = _jc(seed, 4, 0.35)
    n = fbm_grid(w, h, seed + 41, 4, 3.2 + _jc(seed, 2, 0.8), 2.0 + _jc(seed, 3, 0.6))
    base_lut = _BG["marble"]
    out = bytearray()
    for y in range(h):
        v = y / max(1, h - 1)
        base = base_lut[int(v * 255)]
        row = bytearray()
        off = y * w
        for x in range(w):
            t = n[off + x] * levels + warp * math.sin(x / max(1, w - 1) * TAU * 1.5 + v * 3.0)
            floor = math.floor(t)
            edge = min(t - floor, 1.0 - (t - floor))
            line = 1.0 - smoothstep(0.0, 0.09, edge)
            tone = 0.5 + 0.5 * math.sin(floor * 1.7)
            col = mix(base, mix(BG, ACCENT, 0.22), tone * 0.30)
            col = mix(col, mix(ACCENT, TEXT, 0.25), line * 0.24 * k)
            row += bytes(col)
        out += row
    return bytes(out)


def prism_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Грань: low-poly — плоские треугольники гранёной сетки над градиентом."""
    W, H = layout.width, layout.height
    base = _gradient_image(
        [(0.0, scale(BG, 0.55)), (0.5 + _jc(seed, 1, 0.15), mix(BG, ACCENT, 0.07)),
         (1.0, scale(BG, 0.42))], W, H)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rng = random.Random(seed ^ 0x3C1)
    cols = rng.randint(9, 14)
    rows = rng.randint(5, 8)
    cw, ch = W / cols, H / rows
    jit = min(cw, ch) * 0.35

    def px(i: int, j: int):
        # края холста не дрожат: иначе по границе видны щели фона градиента
        xi = 0.0 if i == 0 else cw if i == cols else i * cw + rng.uniform(-jit, jit)
        yj = 0.0 if j == 0 else H if j == rows else j * ch + rng.uniform(-jit, jit)
        return (xi, yj)

    pts = [[px(i, j) for i in range(cols + 1)] for j in range(rows + 1)]
    for j in range(rows):
        for i in range(cols):
            a, b = pts[j][i], pts[j][i + 1]
            c, e = pts[j + 1][i + 1], pts[j + 1][i]
            for tri in ((a, b, c), (a, c, e)):
                t = rng.random()
                col = mix(scale(BG, 0.52), mix(BG, ACCENT, 0.16), t * t)
                d.polygon(tri, fill=col + (rng.randint(90, 170),))
                if rng.random() < 0.30:
                    d.line(list(tri) + [tri[0]],
                           fill=mix(LINE, ACCENT, 0.25) + (rng.randint(20, 50),), width=1)
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


def arcs_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Арки: тонкие концентрические дуги вокруг смещённого центра."""
    W, H = layout.width, layout.height
    base = _gradient_image(
        [(0.0, scale(BG, 0.60)), (0.55, mix(BG, ACCENT2, 0.06)), (1.0, scale(BG, 0.44))], W, H)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rng = random.Random(seed ^ 0x5A2)
    cx = W * (0.5 + _jc(seed, 1, 0.18))
    cy = H * (0.55 + _jc(seed, 2, 0.20))
    spacing = H * rng.uniform(0.050, 0.095)
    phase0 = rng.uniform(0.0, TAU)
    for i in range(rng.randint(16, 24)):
        r = spacing * (i + 1) * rng.uniform(0.92, 1.08)
        if r < 4:
            continue
        start = math.degrees(phase0 + i * 0.35 + rng.uniform(-0.4, 0.4))
        span = rng.uniform(0.9, 4.6)
        col = mix(MUTED, ACCENT, i / 24.0)
        d.arc([cx - r, cy - r, cx + r, cy + r], start, start + math.degrees(span),
              fill=col + (rng.randint(38, 95),), width=rng.choice((2, 2, 3)))
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


def monolith_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Столб: вертикальные полосы разной ширины со швами между ними."""
    W, H = layout.width, layout.height
    base = _gradient_image(
        [(0.0, scale(BG, 0.62)), (1.0, scale(BG, 0.44))], W, H)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rng = random.Random(seed ^ 0x77E)
    unit = W / rng.uniform(18, 30)
    x = 0.0
    while x < W:
        bw = unit * rng.uniform(0.6, 2.4)
        t = rng.random()
        col = mix(scale(BG, 0.66), mix(BG, ACCENT, 0.13), t * t)
        d.rectangle([x, 0, min(W, x + bw), H], fill=col + (rng.randint(70, 160),))
        seam = mix(LINE, ACCENT, rng.uniform(0.0, 0.4))
        d.line([(x, 0), (x, H)], fill=seam + (rng.randint(30, 80),),
               width=rng.choice((1, 1, 2)))
        x += bw
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


def waves_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Зыбь: тонкие горизонтальные синусоиды ветровых волн."""
    W, H = layout.width, layout.height
    base = _gradient_image(
        [(0.0, scale(BG, 0.58)), (0.5, mix(BG, ACCENT, 0.08)), (1.0, scale(BG, 0.42))], W, H)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rng = random.Random(seed ^ 0x9B3)
    n_lines = rng.randint(12, 18)
    amp = H * rng.uniform(0.020, 0.050)
    freq = rng.uniform(2.0, 4.5) + _jc(seed, 2, 0.8)
    phase = _jc(seed, 3, 3.0)
    xs = list(range(0, W + 1, 4))
    for i in range(n_lines):
        yc = H * (i + 0.5) / n_lines + rng.uniform(-H * 0.025, H * 0.025)
        a = amp * rng.uniform(0.6, 1.5)
        ph = phase + i * rng.uniform(0.4, 0.9)
        pts = [(x, yc + a * math.sin(x / max(1, W) * TAU * freq + ph)) for x in xs]
        col = mix(scale(MUTED, 0.85), ACCENT, i / max(1, n_lines - 1))
        d.line(pts, fill=col + (rng.randint(26, 62),), width=rng.choice((1, 2, 2)))
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


def zen_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Энсо: один тонкий круг с просветом на спокойном градиенте."""
    W, H = layout.width, layout.height
    base = _gradient_image(
        [(0.0, scale(BG, 0.55)), (0.6 + _jc(seed, 1, 0.12), mix(BG, ACCENT2, 0.07)),
         (1.0, scale(BG, 0.42))], W, H)
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rng = random.Random(seed ^ 0xC4E)
    cx = W * (0.5 + _jc(seed, 2, 0.15))
    cy = H * (0.5 + _jc(seed, 3, 0.16))
    r = min(W, H) * rng.uniform(0.20, 0.36)
    width = max(2, int(min(W, H) * rng.uniform(0.004, 0.008)))
    gap = rng.uniform(0.2, 1.2)
    start = rng.uniform(0.0, TAU)
    g = r * 1.5
    d.ellipse([cx - g, cy - g, cx + g, cy + g],
              fill=ACCENT + (rng.randint(10, 24),))
    col = mix(ACCENT, TEXT, 0.35)
    d.arc([cx - r, cy - r, cx + r, cy + r],
          math.degrees(start + gap / 2), math.degrees(start + TAU - gap / 2),
          fill=col + (rng.randint(90, 150),), width=width)
    d.arc([cx - r * 1.35, cy - r * 1.35, cx + r * 1.35, cy + r * 1.35],
          math.degrees(start + 1.0), math.degrees(start + 2.2),
          fill=mix(MUTED, ACCENT, 0.5) + (rng.randint(25, 55),), width=1)
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


def _gradient_image(stops, w: int, h: int, horizontal: bool = False) -> Image.Image:
    """Растянутый градиент: полоска в 256 пикселей и ресайз."""
    lut = gradient(stops, 256)
    strip = Image.new("RGB", (256, 1) if horizontal else (1, 256))
    strip.putdata([lut[i] for i in range(256)])
    return strip.resize((w, h), Image.Resampling.BILINEAR)


def rain_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Дождь по стеклу: мягкий градиент и редкие вертикальные штрихи."""
    W, H = layout.width, layout.height
    mid = 0.55 + _jc(seed, 1, 0.14)
    base = _gradient_image(
        [(0.0, scale(BG, 0.55)), (mid, mix(BG, ACCENT, 0.12)), (1.0, scale(BG, 0.40))], W, H
    )
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    rng = random.Random(seed ^ 0x2A1)
    count = int(max(140, int(W * H / 9000)) * rng.uniform(0.8, 2.2))
    slant_max = rng.randint(3, 6)
    for _ in range(count):
        x = rng.randrange(W)
        y0 = rng.randrange(H)
        length = int(H * rng.uniform(0.12, 0.50))
        alpha = rng.randint(18, 70)
        d.line(
            [(x, y0), (x + rng.randint(-slant_max, slant_max), y0 + length)],
            fill=mix(ACCENT, TEXT, 0.35) + (int(alpha * k),),
            width=rng.choice((1, 2, 2, 3)),
        )
    overlay = overlay.filter(ImageFilter.GaussianBlur(0.7))
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


def lattice_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Решётка: тонкая ромбовидная сетка по всему полотну."""
    W, H = layout.width, layout.height
    rng = random.Random(seed ^ 0x1A7)
    mid = 0.6 + _jc(seed, 1, 0.10)
    base = _gradient_image(
        [(0.0, scale(BG, 0.60)), (mid, mix(BG, ACCENT, 0.08)), (1.0, scale(BG, 0.45))], W, H
    )
    overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    step = max(20, int(W // 30 * rng.uniform(0.8, 1.3)))
    phase = rng.uniform(-step, step)
    shear = rng.uniform(0.75, 1.25)
    line_col = mix(ACCENT, TEXT, 0.35)
    alpha_a = int(rng.uniform(30, 52) * k)
    alpha_b = int(rng.uniform(18, 36) * k)
    for i in range(-H // step - 2, W // step + 3):
        x0 = i * step + phase
        d.line([(x0, 0), (x0 + int(H * shear), H)], fill=line_col + (alpha_a,), width=1)
        d.line([(x0, 0), (x0 - int(H * shear), H)], fill=line_col + (alpha_b,), width=1)
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


def bokeh_pipeline(seed: int, layout: Layout, k: float) -> Image.Image:
    """Боке: мягкие круги света, как расфокусированные фонари."""
    W, H = layout.width, layout.height
    base = _gradient_image(
        [(0.0, scale(BG, 0.42)), (0.45, mix(BG, ACCENT, 0.14)), (1.0, scale(BG, 0.38))], W, H
    )
    sw, sh = max(2, W // 4), max(2, H // 4)
    small = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
    d = ImageDraw.Draw(small)
    rng = random.Random(seed ^ 0xB0C)
    unit = min(sw, sh)
    for _ in range(52):
        x = rng.randrange(sw)
        y = rng.randrange(sh)
        r = max(2, int(unit * rng.uniform(0.02, 0.085)))
        alpha = rng.randint(18, 56)
        col = mix(ACCENT, TEXT, rng.uniform(0.10, 0.55))
        d.ellipse((x - r, y - r, x + r, y + r), fill=col + (int(alpha * k),))
    overlay = small.resize((W, H), Image.Resampling.BICUBIC)
    return Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")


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
    horizon = int(H * (0.58 + _jc(seed, 1, 0.11)))
    vpx = int(W * (0.58 + _jc(seed, 2, 0.18)))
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
    "aurora": Style("aurora", "СИЯНИЕ-01", "мягкие полярные ленты", style_aurora),
    "deepfield": Style(
        "deepfield", "ПОЛЕ-07", "тихое звёздное поле", style_deepfield, _detail_deepfield
    ),
    "orbit": Style("orbit", "ОРБИТА-12", "тонкие орбиты вокруг свечения", pipeline=orbit_pipeline),
    "gridhorizon": Style(
        "gridhorizon", "СЕТКА-04", "перспективная сетка", style_gridhorizon, _detail_grid_stars
    ),
    "dune": Style("dune", "ГРЯДА-09", "песчаные гряды", style_dune),
    "rain": Style("rain", "ОСАДКИ-02", "дождь по стеклу", pipeline=rain_pipeline),
    "marble": Style("marble", "ПРОЖИЛКИ-06", "тонкие жилки камня", style_marble),
    "mist": Style("mist", "СЛОЙ-03", "слоистый туман", style_mist),
    "lattice": Style("lattice", "РОМБ-08", "ромбовидная сетка", pipeline=lattice_pipeline),
    "bokeh": Style("bokeh", "ПЯТНО-05", "мягкие пятна света", pipeline=bokeh_pipeline),
    "ridge": Style("ridge", "ХРЕБЕТ-10", "слоистые хребты", pipeline=ridge_pipeline),
    "ripple": Style("ripple", "ВОЛНА-11", "круги по воде", style_ripple),
    "mesh": Style("mesh", "МЕШ-13", "плавные пятна цвета", style_mesh),
    "strata": Style("strata", "ПОРОДА-14", "осадочные слои", style_strata),
    "topo": Style("topo", "ТОПО-15", "изогимы рельефа", style_topo),
    "prism": Style("prism", "ГРАНЬ-16", "low-poly грани", pipeline=prism_pipeline),
    "arcs": Style("arcs", "АРКИ-17", "тонкие концентрические дуги", pipeline=arcs_pipeline),
    "monolith": Style("monolith", "СТОЛБ-18", "вертикальные полосы",
                      pipeline=monolith_pipeline),
    "waves": Style("waves", "ЗЫБЬ-19", "ветровые волны", pipeline=waves_pipeline),
    "zen": Style("zen", "ЭНСО-20", "один тонкий круг", pipeline=zen_pipeline),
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
    need = max(max(p.px_per_mm) for p in desk.panels)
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
    desk_layout = Layout(w, h, layout.monitors, desk=layout.desk)
    picture = _render_at(style, seed, desk_layout, k)

    canvas = Image.new("RGB", (layout.width, layout.height), BG)
    for p in desk.panels:
        x0 = (p.mm_rect[0] - desk.left_mm) / desk.width_mm * w
        y0 = (p.mm_rect[1] - desk.top_mm) / desk.height_mm * h
        x1 = x0 + p.mm_rect[2] / desk.width_mm * w
        y1 = y0 + p.mm_rect[3] / desk.height_mm * h
        box = (
            max(0, min(w - 1, int(x0))),
            max(0, min(h - 1, int(y0))),
            max(1, min(w, int(round(x1)))),
            max(1, min(h, int(round(y1)))),
        )
        if box[2] <= box[0] or box[3] <= box[1]:
            continue
        tile = picture.crop(box).resize((p.canvas[2], p.canvas[3]), Image.Resampling.BICUBIC)
        canvas.paste(tile, (p.canvas[0], p.canvas[1]))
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
    if layout is None:
        raise DeskGeometryError(
            "полотно без миллиметров: Layout собран не из wallfit.probe"
        )
    desk = layout.desk
    if desk is None:
        raise DeskGeometryError(
            "полотно без миллиметров: Layout собран не из wallfit.probe"
        )
    st = STYLES[style]
    t0 = time.time()

    k = 1.0

    def draw(intensity: float) -> Image.Image:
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
    # W-016: уникальный временный файл рядом с целью.
    import os
    import tempfile

    fd, tmp_name = tempfile.mkstemp(dir=out_path.parent, prefix=f".{out_path.stem}.", suffix=".tmp")
    os.close(fd)
    tmp = Path(tmp_name)
    info = PngImagePlugin.PngInfo()
    info.add_text("wallgen.style", style)
    info.add_text("wallgen.seed", str(seed))
    info.add_text("wallgen.canvas", f"{layout.width}x{layout.height}")
    info.add_text("wallgen.metrics", str(after.as_dict()))
    try:
        im.save(tmp, "PNG", compress_level=6, pnginfo=info)
        os.replace(tmp, out_path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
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
