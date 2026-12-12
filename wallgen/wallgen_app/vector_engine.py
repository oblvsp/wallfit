"""Реестр 30 векторных сюжетов (спека §4): слаг, фраза, палитра, набор примитивов.

Геометрия переписана под предмет из `note` и гайды `PANEL_GUIDES`,
палитры — токены варианта v1 темы LMintAI (`palette.json`, `palettes.get("v1")`).
title/note не меняются — источник истины о сюжете (Ruling 8). Повторяющиеся мотивы
(сосны, колосья, звёзды, rings, гравировка) собраны в чистые функции-хелперы ниже:
возвращают кортеж примитивов, детерминированы (один seed — один и тот же SVG).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

CANVAS_W, CANVAS_H = 4024, 1920


class SceneError(RuntimeError):
    """Сюжет или его примитивы не годятся: отказ вслух, фолбэка нет (спека §5)."""


class VectorGeometryError(RuntimeError):
    """Геометрия стола не получена: SVG не строится вовсе."""


@dataclass(frozen=True)
class Scene:
    slug: str
    title: str
    note: str
    palette: tuple[str, ...]
    ops: tuple = ()


# title/note — `prompts.txt`, раздел `== gigachat minimal ==` (Ruling 8): заголовок
# `fNN name` и первая описательная строка base-промпта левой панели.
# Токены темы LMintAI, вариант v1 (`palette.json`): bg #0F1115, surface/panel #171A21,
# line #232833, text #E6E8EB, muted #9AA4B2, accent #4CC38A, accent2 #6FD7A1,
# warn #E0B341, bad #E5484D, link #7CB3FF. Порядок кортежа сюжета: фон (тёмный),
# затем акценты; дубликат запрещён, hex строго заглавный.
def _jit(i, seed=0.0):
    """Детерминированный псевдослучайный [0..1): один seed — один и тот же SVG."""
    return (math.sin(i * 127.1 + seed * 311.7) * 43758.5453) % 1.0


def _ridge(x0, x1, y_base, peaks, amp, k, seed=0.0, close_y=1.05, highlight=None):
    """Горный хребет: замкнутый многоугольник плюс необязательная подсветка гребня."""
    n = peaks * 2
    ridge = [(x0, y_base)]
    for i in range(1, n):
        x = x0 + (x1 - x0) * i / n
        y = y_base - (amp * (0.35 + 0.65 * _jit(i, seed)) if i % 2 else 0.0)
        ridge.append((round(x, 4), round(y, 4)))
    ridge.append((x1, y_base))
    out = [("poly", [(round(x0, 4), close_y)] + ridge + [(round(x1, 4), close_y)], k)]
    if highlight is not None:
        out.append(("line", ridge[1:-1], 2, highlight))
    return tuple(out)


def _dune(y_base, amp, k, crest_k, seed=0.0, phase=0.0, close_y=1.05, n=18):
    """Слой дюн: плавная кривая (полигон) + линия гребня."""
    pts = []
    for j in range(n + 1):
        x = j / n
        y = y_base - amp * math.sin(math.pi * (x * 1.25 + phase)) * (0.55 + 0.45 * _jit(j, seed))
        pts.append((round(x, 4), round(y, 4)))
    return (("poly", [(0.0, close_y)] + pts + [(1.0, close_y)], k),
            ("line", pts[1:-1], 3, crest_k))


def _pine_row(count, x0, x1, y_base, h, w, k, seed=0.0, trunk_k=None):
    """Ряд сосен: ствол и три яруса кроны на каждое дерево (4 примитива)."""
    out = []
    tk = trunk_k if trunk_k is not None else k
    for i in range(count):
        t = i / max(count - 1, 1)
        cx = x0 + (x1 - x0) * t + (_jit(i, seed) - 0.5) * 0.012
        hh = h * (0.7 + 0.6 * _jit(i, seed))
        ww = w * (0.8 + 0.4 * _jit(i, seed + 3.0))
        out.append(("line", [(round(cx, 4), y_base), (round(cx, 4), round(y_base - hh * 0.3, 4))], 3, tk))
        for j in range(3):
            apex = y_base - hh * (0.45 + 0.27 * j)
            base = y_base - hh * (0.12 + 0.27 * j)
            half = ww * (1.0 - 0.22 * j)
            out.append(("poly", [(round(cx - half, 4), round(base, 4)),
                                 (round(cx + half, 4), round(base, 4)),
                                 (round(cx, 4), round(apex, 4))], k))
    return tuple(out)


def _wheat(count, x0, x1, y_base, h, lean, k, k2, seed=0.0):
    """Колос пшеницы: стебель, шесть зёрен, ость (8 примитивов)."""
    out = []
    for i in range(count):
        t = i / max(count - 1, 1)
        bx = x0 + (x1 - x0) * t + (_jit(i, seed) - 0.5) * 0.01
        hh = h * (0.75 + 0.5 * _jit(i, seed + 1.0))
        lx = lean * hh
        top = (round(bx + lx, 4), round(y_base - hh, 4))
        mid = (round(bx + lx * 0.35, 4), round(y_base - hh * 0.55, 4))
        out.append(("line", [(round(bx, 4), y_base), mid, top], 3, k))
        for g in range(6):
            gt = g / 5.0
            gx = bx + lx * (0.62 + 0.38 * gt)
            gy = y_base - hh * (0.62 + 0.38 * gt)
            side = 1 if g % 2 else -1
            out.append(("line", [(round(gx, 4), round(gy, 4)),
                                 (round(gx + side * 0.008, 4), round(gy - 0.022, 4))], 2, k2))
        out.append(("line", [top, (round(top[0] + lx * 0.15, 4), round(top[1] - 0.03, 4))], 2, k2))
    return tuple(out)


def _star_sky(count, k, k2, seed=0.0, y_max=0.72, r_min=0.0025, r_max=0.007):
    """Рассеянное звёздное поле: детерминированные точки, часть акцентным цветом."""
    out = []
    for i in range(count):
        x = _jit(i, seed)
        y = _jit(i, seed + 5.0) * y_max
        r = r_min + (r_max - r_min) * _jit(i, seed + 9.0)
        kk = k2 if _jit(i, seed + 13.0) < 0.18 else k
        out.append(("disc", round(x, 4), round(y, 4), round(r, 4), kk))
    return tuple(out)


def _contours(count, x_ends, y0, y1, k, k_idx, seed=0.0, amp=0.05):
    """Топографические линии: входят с левого края, разной длины; каждая — 1 примитив."""
    out = []
    for i in range(count):
        t = i / max(count - 1, 1)
        y_base = y0 + (y1 - y0) * t
        x_end = x_ends[i % len(x_ends)]
        pts = []
        n = 24
        for j in range(n + 1):
            x = x_end * j / n
            y = y_base + amp * math.sin(6.0 * x + i * 0.9) * (0.4 + 0.6 * _jit(i, seed))
            pts.append((round(x, 4), round(y, 4)))
        index = i % 6 == 5
        out.append(("line", pts, 5 if index else 2, k_idx if index else k))
    return tuple(out)


def _glints(count, x0, x1, y0, y1, ks, seed=0.0, w=2):
    """Короткие блики на воде: горизонтальные штрихи, цвет циклически по ks."""
    out = []
    for i in range(count):
        cx = x0 + (x1 - x0) * _jit(i, seed)
        cy = y0 + (y1 - y0) * _jit(i, seed + 2.0)
        half = 0.008 + 0.02 * _jit(i, seed + 4.0)
        out.append(("line", [(round(cx - half, 4), round(cy, 4)),
                             (round(cx + half, 4), round(cy, 4))], w, ks[i % len(ks)]))
    return tuple(out)


def _ripples(cx, cy, count, r0, dr, ks, w=3):
    """Концентрические кольца волн."""
    return tuple(("ring", cx, cy, round(r0 + dr * i, 4), w, ks[i % len(ks)])
                 for i in range(count))


def _dot_grid(cols, rows, k, k_fade, k_acc, r0=0.006, r1=0.002, seed=0.0, acc_thresh=0.03):
    """Регулярная сетка точек: радиус и цвет угасают к правому краю (гайд f10)."""
    out = []
    for iy in range(rows):
        for ix in range(cols):
            t = ix / max(cols - 1, 1)
            r = r0 + (r1 - r0) * t
            if _jit(ix * 13 + iy * 7, seed) < acc_thresh:
                kk = k_acc
            elif t > 0.88:
                kk = k_fade
            else:
                kk = k
            out.append(("disc", round((ix + 0.5) / cols, 4), round((iy + 0.5) / rows, 4),
                        round(r, 4), kk))
    return tuple(out)


def _rain(count, k, k2, seed=0.0, y_top=0.04, y_bot=0.72, slant=0.06):
    """Косые дождевые штрихи: каждый — одна ломаная."""
    out = []
    for i in range(count):
        x = 0.02 + 0.96 * _jit(i, seed)
        yt = y_top + (y_bot - y_top - 0.3) * _jit(i, seed + 1.0)
        ln = 0.22 + 0.18 * _jit(i, seed + 2.0)
        out.append(("line", [(round(x, 4), round(yt, 4)),
                             (round(x + slant * ln, 4), round(yt + ln, 4))],
                    2, k2 if _jit(i, seed + 3.0) < 0.25 else k))
    return tuple(out)


def _skyline(count, x0, x1, y_base, h_max, k, k_win, seed=0.0, fade=True):
    """Силуэт города: полигон здания + светящиеся окна; с fade — ниже к правому краю."""
    out = []
    for i in range(count):
        t = i / max(count - 1, 1)
        bw = (x1 - x0) / count * (0.6 + 0.5 * _jit(i, seed))
        bx = x0 + (x1 - x0) * t
        profile = (0.25 + 0.75 * (1.0 - t)) if fade else (0.4 + 0.6 * _jit(i, seed + 5.0))
        bh = h_max * profile * (0.55 + 0.45 * _jit(i, seed + 1.0))
        top = y_base - bh
        out.append(("poly", [(round(bx, 4), y_base), (round(bx, 4), round(top, 4)),
                             (round(bx + bw, 4), round(top, 4)), (round(bx + bw, 4), y_base)], k))
        rows = max(1, int(bh / 0.05))
        for r in range(rows):
            if _jit(i * 31 + r, seed + 2.0) < 0.45:
                wy = top + 0.02 + r * (bh - 0.03) / rows
                out.append(("disc", round(bx + bw * 0.5, 4), round(wy, 4), 0.0035, k_win))
    return tuple(out)


def _blossom(cx, cy, r, k, kc):
    """Цветок сакуры: пять лепестков-дисков и центр (6 примитивов)."""
    out = []
    for p in range(5):
        a = math.pi * 2 * p / 5 - math.pi / 2
        out.append(("disc", round(cx + r * 0.85 * math.cos(a), 4),
                      round(cy + r * 0.85 * math.sin(a), 4), round(r * 0.62, 4), k))
    out.append(("disc", cx, cy, round(r * 0.3, 4), kc))
    return tuple(out)


def _feather(cx, cy, length, angle, n_barbs, k, k2):
    """Перо: стержень и двойные барбы под углом (1 + 2*n_barbs примитивов)."""
    dx, dy = math.cos(angle), math.sin(angle)
    tip = (round(cx + dx * length, 4), round(cy + dy * length, 4))
    mid = (round(cx + dx * length * 0.5, 4), round(cy + dy * length * 0.5, 4))
    out = [("line", [(cx, cy), mid, tip], 3, k)]
    nx, ny = -dy, dx
    for b in range(n_barbs):
        t = 0.15 + 0.8 * b / max(n_barbs - 1, 1)
        px, py = cx + dx * length * t, cy + dy * length * t
        bl = length * 0.28 * math.sin(math.pi * t)
        out.append(("line", [(round(px, 4), round(py, 4)),
                             (round(px + nx * bl, 4), round(py + ny * bl, 4))],
                    2, k2 if b % 3 == 0 else k))
        out.append(("line", [(round(px, 4), round(py, 4)),
                             (round(px - nx * bl * 0.8, 4), round(py - ny * bl * 0.8, 4))],
                    2, k))
    return tuple(out)


def _grooves(count, y0, y1, k, k2, w=3):
    """Гравировка песка: параллельные борозды, каждая — hline; часть акцентом."""
    return tuple(("hline", round(y0 + (y1 - y0) * i / max(count - 1, 1), 4),
                  w, k2 if i % 5 == 2 else k) for i in range(count))


def _ink_mountains(n_pts, x0, x1, y0, y1, amp, k, seed=0.0, w=4):
    """Непрерывная линия туши: горный профиль с пиками (1 примитив)."""
    pts = []
    for j in range(n_pts):
        t = j / (n_pts - 1)
        x = x0 + (x1 - x0) * t
        base = y0 + (y1 - y0) * t
        peak = amp * math.sin(math.pi * t) * (0.5 + 0.5 * _jit(j * 3, seed))
        pts.append((round(x, 4), round(base - peak, 4)))
    return (("line", pts, w, k),)


def _dune_ripples(count, x0, x1, y0, y1, k, seed=0.0, w=2):
    """Веерные штрихи-ripples на склоне дюны."""
    out = []
    for i in range(count):
        cx = x0 + (x1 - x0) * _jit(i, seed)
        cy = y0 + (y1 - y0) * _jit(i, seed + 2.0)
        half = 0.01 + 0.025 * _jit(i, seed + 4.0)
        out.append(("line", [(round(cx - half, 4), round(cy, 4)),
                             (round(cx + half, 4), round(cy - 0.008, 4))], w, k))
    return tuple(out)


def _hatch(count, k, seed=0.0, y0=0.05, y1=0.95, w=1):
    """Почти невидимые горизонтальные штрихи фактуры (бумага, небо, campo)."""
    return tuple(("hline", round(y0 + (y1 - y0) * _jit(i, seed), 4), w, k)
                 for i in range(count))


SCENES: dict[str, Scene] = {
    # f01 — рассветное солнце над линией горизонта и дальними горами
    "f01": Scene(
        slug="f01",
        title="f01 sun-disc-dawn",
        note="vast smooth dawn sky in muted peach and dusty rose with one thin "
             "horizon line entering from the right edge, distant low mountains "
             "silhouette on that line",
        palette=("#0F1115", "#171A21", "#E0B341", "#E6E8EB", "#9AA4B2"),
        ops=(("bg",),
             ("band", 0.00, 0.30, 1), ("band", 0.30, 0.48, 0), ("band", 0.48, 0.58, 1),
             ("band", 0.58, 0.62, 2), ("band", 0.62, 1.00, 1),
             ("disc", 0.50, 0.40, 0.09, 2),
             ("ring", 0.50, 0.40, 0.14, 3, 4), ("ring", 0.50, 0.40, 0.20, 2, 1),
             ("hline", 0.62, 4, 3),
             *_ridge(0.0, 1.0, 0.62, 4, 0.16, 4, seed=1.0),
             *_ridge(0.0, 1.0, 0.62, 6, 0.09, 1, seed=5.0, highlight=4),
             ("poly", [(0.05, 0.62), (0.13, 0.56), (0.22, 0.62)], 1),
             ("poly", [(0.30, 0.62), (0.40, 0.55), (0.52, 0.62)], 1),
             ("poly", [(0.62, 0.62), (0.72, 0.57), (0.84, 0.62)], 1),
             ("poly", [(0.86, 0.62), (0.94, 0.58), (1.00, 0.62)], 1),
             ("poly", [(0.44, 0.62), (0.55, 0.58), (0.66, 0.62)], 4),
             *_star_sky(12, 3, 2, seed=2.0, y_max=0.30),
             *_glints(12, 0.05, 0.95, 0.66, 0.92, (4, 2), seed=7.0),
             ("hline", 0.70, 2, 4), ("hline", 0.82, 2, 4)),
    ),
    # f02 — ночное небо: рассеянные звёзды и полумесяц в верхней трети
    "f02": Scene(
        slug="f02",
        title="f02 moon-row-night",
        note="deep navy night sky with tiny scattered silver star dots and one "
             "small crescent moon in the upper third",
        palette=("#0F1115", "#E6E8EB", "#9AA4B2", "#E0B341"),
        ops=(("bg",),
             *_star_sky(64, 1, 2, seed=1.0, y_max=0.92, r_min=0.002, r_max=0.006),
             ("disc", 0.78, 0.22, 0.050, 3), ("disc", 0.80, 0.205, 0.042, 0),
             ("disc", 0.15, 0.30, 0.010, 1), ("disc", 0.42, 0.12, 0.012, 1),
             ("disc", 0.63, 0.42, 0.009, 1), ("disc", 0.88, 0.55, 0.011, 2),
             ("disc", 0.30, 0.62, 0.008, 1), ("disc", 0.55, 0.78, 0.010, 2)),
    ),
    # f03 — слои песчаных дюн над открытым небом
    "f03": Scene(
        slug="f03",
        title="f03 layered-dunes",
        note="first smooth sand dune layers in light muted amber and sand tones, "
             "clean flowing curves only, big open sky above",
        palette=("#0F1115", "#E0B341", "#E6E8EB", "#9AA4B2"),
        ops=(("bg",),
             ("disc", 0.16, 0.16, 0.045, 1), ("ring", 0.16, 0.16, 0.075, 2, 3),
             *_dune(0.52, 0.06, 1, 3, seed=1.0, phase=0.10),
             *_dune(0.60, 0.07, 1, 2, seed=2.0, phase=0.35),
             *_dune(0.68, 0.08, 3, 2, seed=3.0, phase=0.55),
             *_dune(0.76, 0.09, 1, 3, seed=4.0, phase=0.80),
             *_dune(0.84, 0.10, 3, 2, seed=5.0, phase=1.05),
             *_dune(0.92, 0.10, 1, 2, seed=6.0, phase=1.30),
             *_dune_ripples(24, 0.05, 0.95, 0.58, 0.95, 2, seed=9.0),
             ("hline", 0.50, 2, 3)),
    ),
    # f04 — сосны между туманными полосами
    "f04": Scene(
        slug="f04",
        title="f04 fog-pines",
        note="a few tiny pine tree silhouettes standing between clean horizontal "
             "fog bands, sparse and distant",
        palette=("#171A21", "#9AA4B2", "#E6E8EB", "#0F1115"),
        ops=(("bg",),
             ("band", 0.28, 0.32, 1), ("band", 0.50, 0.54, 1), ("band", 0.72, 0.76, 1),
             ("hline", 0.28, 2, 3), ("hline", 0.32, 2, 3),
             ("hline", 0.50, 2, 3), ("hline", 0.54, 2, 3),
             ("hline", 0.72, 2, 3), ("hline", 0.76, 2, 3),
             *_pine_row(8, 0.03, 0.97, 0.49, 0.13, 0.020, 2, seed=1.0, trunk_k=3),
             *_pine_row(7, 0.05, 0.95, 0.71, 0.17, 0.024, 2, seed=4.0, trunk_k=3),
             *_pine_row(6, 0.08, 0.92, 0.97, 0.24, 0.030, 2, seed=8.0, trunk_k=3)),
    ),
    # f05 — топографические контуры с левого края
    "f05": Scene(
        slug="f05",
        title="f05 topo-contours",
        note="thin elegant topographic contour lines entering from the left edge, "
             "partially open, on warm cream background",
        palette=("#171A21", "#232833", "#E0B341", "#9AA4B2", "#E6E8EB"),
        ops=(("bg",),
             *_contours(36, (0.55, 0.70, 0.85, 0.98, 0.62, 0.90), 0.12, 0.88,
                        3, 2, seed=1.0, amp=0.06),
             ("disc", 0.22, 0.30, 0.006, 2), ("disc", 0.48, 0.52, 0.006, 2),
             ("disc", 0.70, 0.36, 0.006, 2), ("disc", 0.86, 0.64, 0.006, 2),
             ("hline", 0.05, 2, 1), ("hline", 0.95, 2, 1),
             ("line", [(0.02, 0.07), (0.06, 0.07)], 2, 4),
             ("line", [(0.94, 0.07), (0.98, 0.07)], 2, 4),
             ("line", [(0.02, 0.93), (0.06, 0.93)], 2, 4),
             ("line", [(0.94, 0.93), (0.98, 0.93)], 2, 4)),
    ),
    # f06 — два полупрозрачных слоя бумаги по диагонали с левого края
    "f06": Scene(
        slug="f06",
        title="f06 paper-layers",
        note="two large translucent rounded paper layers entering diagonally from "
             "the left edge with clean shadows between",
        palette=("#0F1115", "#171A21", "#E6E8EB", "#9AA4B2", "#7CB3FF"),
        ops=(("bg",),
             ("poly", [(0.02, 0.16), (0.60, 0.06), (0.78, 0.48), (0.18, 0.60)], 1),
             ("poly", [(-0.05, 0.10), (0.55, 0.02), (0.72, 0.42), (0.10, 0.55)], 3),
             ("line", [(-0.05, 0.10), (0.55, 0.02), (0.72, 0.42)], 2, 2),
             ("line", [(0.10, 0.20), (0.45, 0.30)], 1, 1),
             ("line", [(0.20, 0.45), (0.55, 0.35)], 1, 1),
             ("line", [(0.30, 0.10), (0.50, 0.38)], 1, 1),
             ("line", [(0.15, 0.30), (0.60, 0.22)], 1, 1),
             ("poly", [(0.34, 0.42), (0.88, 0.30), (1.02, 0.74), (0.48, 0.90)], 1),
             ("poly", [(0.28, 0.36), (0.82, 0.26), (0.96, 0.70), (0.42, 0.84)], 2),
             ("line", [(0.28, 0.36), (0.82, 0.26), (0.96, 0.70)], 2, 3),
             ("line", [(0.45, 0.50), (0.80, 0.58)], 1, 1),
             ("line", [(0.55, 0.75), (0.85, 0.65)], 1, 1),
             ("line", [(0.60, 0.32), (0.78, 0.62)], 1, 1),
             ("line", [(0.40, 0.62), (0.88, 0.52)], 1, 1),
             *_hatch(20, 1, seed=3.0),
             ("disc", 0.12, 0.78, 0.005, 3), ("disc", 0.30, 0.86, 0.004, 3),
             ("disc", 0.52, 0.80, 0.005, 3), ("disc", 0.68, 0.90, 0.004, 3),
             ("disc", 0.84, 0.82, 0.005, 4), ("disc", 0.92, 0.14, 0.005, 4),
             ("disc", 0.06, 0.66, 0.004, 3), ("disc", 0.44, 0.12, 0.004, 4)),
    ),
    # f07 — дуотон-постер баухаус: синяя зона слева, кремовая справа, диск в центре
    "f07": Scene(
        slug="f07",
        title="f07 duotone-circle",
        note="clean dusty blue field with a cream zone entering from the right "
             "edge, bauhaus poster style, flat colors only",
        palette=("#0F1115", "#171A21", "#7CB3FF", "#E6E8EB", "#E0B341", "#E5484D"),
        ops=(("bg",),
             ("poly", [(0.0, 0.0), (0.32, 0.0), (0.32, 1.0), (0.0, 1.0)], 2),
             ("poly", [(0.68, 0.0), (1.0, 0.0), (1.0, 1.0), (0.68, 1.0)], 3),
             ("disc", 0.50, 0.45, 0.26, 4),
             ("ring", 0.50, 0.45, 0.32, 4, 3), ("ring", 0.50, 0.45, 0.38, 2, 5),
             ("hline", 0.12, 3, 4), ("hline", 0.24, 2, 3), ("hline", 0.76, 2, 3),
             ("hline", 0.88, 3, 4),
             ("line", [(0.40, 0.0), (0.40, 1.0)], 3, 1),
             ("line", [(0.60, 0.0), (0.60, 1.0)], 3, 1),
             ("line", [(0.10, 0.50), (0.30, 0.50)], 4, 5),
             ("line", [(0.70, 0.50), (0.90, 0.50)], 4, 5),
             ("disc", 0.16, 0.22, 0.020, 5), ("disc", 0.84, 0.78, 0.020, 5),
             ("disc", 0.16, 0.78, 0.014, 4), ("disc", 0.84, 0.22, 0.014, 4),
             ("poly", [(0.05, 0.05), (0.13, 0.05), (0.13, 0.13), (0.05, 0.13)], 4),
             ("poly", [(0.87, 0.87), (0.95, 0.87), (0.95, 0.95), (0.87, 0.95)], 4),
             *_hatch(8, 1, seed=5.0, y0=0.30, y1=0.70),
             ("disc", 0.50, 0.12, 0.012, 5), ("disc", 0.50, 0.88, 0.012, 5),
             ("poly", [(0.06, 0.86), (0.12, 0.86), (0.12, 0.92), (0.06, 0.92)], 5),
             ("poly", [(0.88, 0.08), (0.94, 0.08), (0.94, 0.14), (0.88, 0.14)], 2),
             ("disc", 0.26, 0.50, 0.016, 4), ("disc", 0.74, 0.50, 0.016, 5),
             ("line", [(0.02, 0.66), (0.30, 0.66)], 2, 5),
             ("line", [(0.70, 0.34), (0.98, 0.34)], 2, 4),
             ("hline", 0.40, 2, 4), ("hline", 0.60, 2, 3),
             ("disc", 0.50, 0.05, 0.010, 2), ("disc", 0.50, 0.95, 0.010, 5)),
    ),
    # f08 — единая линия туши, растущая слева, стиль суми-э
    "f08": Scene(
        slug="f08",
        title="f08 mountain-ink-line",
        note="a single continuous thin charcoal ink line entering from the left "
             "and rising gently, sumi-e style on warm ivory paper background",
        palette=("#171A21", "#232833", "#E6E8EB", "#9AA4B2", "#E5484D"),
        ops=(("bg",),
             *_ink_mountains(40, 0.02, 0.98, 0.72, 0.38, 0.16, 2, seed=1.0, w=4),
             ("line", [(0.05, 0.78), (0.30, 0.66), (0.55, 0.72), (0.80, 0.62), (0.96, 0.68)],
                      2, 3),
             ("hline", 0.56, 2, 3), ("hline", 0.63, 2, 3), ("hline", 0.70, 2, 3),
             ("disc", 0.82, 0.18, 0.035, 4),
             ("disc", 0.93, 0.86, 0.018, 4),
             *_glints(28, 0.06, 0.94, 0.44, 0.66, (3, 1), seed=2.0, w=2),
             *_hatch(8, 1, seed=6.0, y0=0.08, y1=0.34),
             ("line", [(0.10, 0.86), (0.26, 0.80), (0.44, 0.84)], 2, 3)),
    ),
    # f09 — спокойное море: ступенчатые полосы, пустой горизонт
    "f09": Scene(
        slug="f09",
        title="f09 calm-sea-sail",
        note="flat horizontal sea bands in graded dusty blues with an empty "
             "horizon, calm and minimal",
        palette=("#0F1115", "#171A21", "#232833", "#7CB3FF", "#9AA4B2", "#E6E8EB"),
        ops=(("bg",),
             ("band", 0.50, 0.60, 1), ("band", 0.60, 0.72, 2),
             ("band", 0.72, 0.86, 1), ("band", 0.86, 1.00, 2),
             ("hline", 0.50, 3, 4),
             ("poly", [(0.20, 0.30), (0.34, 0.27), (0.46, 0.31), (0.30, 0.34)], 4),
             ("poly", [(0.66, 0.22), (0.80, 0.19), (0.92, 0.23), (0.76, 0.26)], 4),
             *_glints(30, 0.04, 0.96, 0.53, 0.96, (3, 4, 5), seed=3.0),
             *_hatch(4, 1, seed=8.0, y0=0.10, y1=0.44)),
    ),
    # f10 — точная сетка точек, угасающая к правому краю
    "f10": Scene(
        slug="f10",
        title="f10 dot-grid",
        note="a sparse regular grid of small graphite grey dots on warm off-white "
             "background with one or two dots accented in muted orange, precise "
             "and rhythmic",
        palette=("#171A21", "#9AA4B2", "#232833", "#E0B341"),
        ops=(("bg",),
             # acc_thresh=0.01 при seed=1.0 акцентирует ровно одну точку сетки —
             # суммарно с явным диском «one or two» из note
             *_dot_grid(17, 8, 1, 2, 3, r0=0.006, r1=0.0045, seed=1.0, acc_thresh=0.01),
             ("disc", 0.82, 0.50, 0.008, 3)),
    ),
    # f11 — тёмная дюна под ночным небом с полумесяцем
    "f11": Scene(
        slug="f11",
        title="f11 desert-crescent",
        note="one smooth dark dune curve rising from the left edge under a deep "
             "charcoal blue night sky, minimal and quiet",
        palette=("#0F1115", "#171A21", "#232833", "#9AA4B2", "#E6E8EB", "#E0B341"),
        ops=(("bg",),
             *_star_sky(18, 4, 3, seed=3.0, y_max=0.50),
             ("disc", 0.25, 0.18, 0.045, 5), ("disc", 0.27, 0.165, 0.038, 0),
             ("poly", [(0.0, 1.05), (0.0, 0.52), (0.10, 0.46), (0.22, 0.50), (0.40, 0.60),
                       (0.60, 0.68), (0.80, 0.73), (1.0, 0.76), (1.0, 1.05)], 2),
             ("line", [(0.0, 0.52), (0.10, 0.46), (0.22, 0.50), (0.40, 0.60), (0.60, 0.68),
                       (0.80, 0.73), (1.0, 0.76)], 3, 3),
             ("poly", [(0.0, 1.05), (0.0, 0.66), (0.25, 0.60), (0.55, 0.66), (0.80, 0.62),
                       (1.0, 0.66), (1.0, 1.05)], 1),
             *_dune_ripples(16, 0.05, 0.95, 0.60, 0.92, 1, seed=11.0),
             *_dune_ripples(5, 0.55, 0.97, 0.60, 0.92, 3, seed=16.0),
             ("disc", 0.35, 0.88, 0.006, 3), ("disc", 0.58, 0.82, 0.005, 3),
             ("disc", 0.74, 0.90, 0.006, 3)),
    ),
    # f12 — колосья пшеницы, наклонённые вправо, от левого края
    "f12": Scene(
        slug="f12",
        title="f12 wheat-stalks",
        note="a few minimal wheat stalk silhouettes leaning softly to the right, "
             "entering from the left edge",
        palette=("#0F1115", "#171A21", "#E0B341", "#9AA4B2", "#E6E8EB"),
        ops=(("bg",),
             ("band", 0.955, 1.00, 1),
             *_wheat(7, 0.01, 0.93, 0.955, 0.50, 0.12, 2, 4, seed=1.0),
             *_wheat(4, 0.10, 0.85, 0.955, 0.30, 0.10, 2, 3, seed=6.0),
             ("line", [(0.05, 0.20), (0.35, 0.17), (0.65, 0.20)], 2, 3),
             ("line", [(0.40, 0.30), (0.70, 0.27), (0.95, 0.30)], 2, 3)),
    ),
    # f13 — постер: полоса горизонта входит с правого края, солнце-арка
    "f13": Scene(
        slug="f13",
        title="f13 sun-arch-stripes",
        note="clean cream sky with a flat muted brick red horizon band entering "
             "from the right edge, poster style flat colors",
        palette=("#0F1115", "#E5484D", "#E0B341", "#E6E8EB", "#9AA4B2"),
        ops=(("bg",),
             ("disc", 0.72, 0.30, 0.10, 2),
             ("ring", 0.72, 0.30, 0.15, 3, 3), ("ring", 0.72, 0.30, 0.20, 2, 4),
             ("poly", [(0.35, 0.58), (1.0, 0.58), (1.0, 0.63), (0.35, 0.63)], 1),
             ("poly", [(0.50, 0.66), (1.0, 0.66), (1.0, 0.70), (0.50, 0.70)], 2),
             ("poly", [(0.25, 0.74), (1.0, 0.74), (1.0, 0.80), (0.25, 0.80)], 1),
             ("poly", [(0.0, 0.62), (0.42, 0.62), (0.42, 0.66), (0.0, 0.66)], 4),
             ("poly", [(0.0, 0.70), (0.30, 0.70), (0.30, 0.73), (0.0, 0.73)], 3),
             ("poly", [(0.60, 0.52), (0.84, 0.52), (0.84, 0.55), (0.60, 0.55)], 2),
             ("poly", [(0.63, 0.47), (0.81, 0.47), (0.81, 0.50), (0.63, 0.50)], 3),
             ("poly", [(0.66, 0.43), (0.78, 0.43), (0.78, 0.455), (0.66, 0.455)], 4),
             ("poly", [(0.685, 0.40), (0.755, 0.40), (0.755, 0.42), (0.685, 0.42)], 2),
             ("line", [(0.72, 0.10), (0.72, 0.16)], 3, 2),
             ("line", [(0.72, 0.44), (0.72, 0.50)], 3, 2),
             ("line", [(0.56, 0.30), (0.62, 0.30)], 3, 2),
             ("line", [(0.82, 0.30), (0.88, 0.30)], 3, 2),
             ("line", [(0.60, 0.18), (0.645, 0.225)], 3, 2),
             ("line", [(0.795, 0.375), (0.84, 0.42)], 3, 2),
             ("line", [(0.60, 0.42), (0.645, 0.375)], 3, 2),
             ("line", [(0.795, 0.225), (0.84, 0.18)], 3, 2),
             ("disc", 0.15, 0.20, 0.012, 1), ("disc", 0.30, 0.35, 0.010, 2),
             ("disc", 0.50, 0.15, 0.010, 4), ("disc", 0.88, 0.88, 0.012, 1),
             ("disc", 0.12, 0.85, 0.010, 2), ("disc", 0.45, 0.90, 0.010, 4),
             ("hline", 0.56, 2, 4), ("hline", 0.84, 2, 4),
             ("poly", [(0.40, 0.555), (1.0, 0.555), (1.0, 0.57), (0.40, 0.57)], 4),
             ("poly", [(0.55, 0.715), (1.0, 0.715), (1.0, 0.725), (0.55, 0.725)], 3),
             ("poly", [(0.0, 0.77), (0.20, 0.77), (0.20, 0.785), (0.0, 0.785)], 2),
             ("ring", 0.72, 0.30, 0.26, 1, 1), ("ring", 0.72, 0.30, 0.32, 1, 4),
             ("disc", 0.20, 0.50, 0.008, 1), ("disc", 0.60, 0.86, 0.008, 4),
             ("line", [(0.50, 0.24), (0.545, 0.285)], 2, 4),
             ("line", [(0.90, 0.36), (0.945, 0.405)], 2, 4),
             ("disc", 0.35, 0.68, 0.007, 2), ("disc", 0.78, 0.90, 0.007, 1)),
    ),
    # f14 — два низкополигональных камня с нижнего края на спокойном поле
    "f14": Scene(
        slug="f14",
        title="f14 lowpoly-crystal",
        note="a plain muted teal field with two small low-poly rocks entering "
             "from the bottom edge, clean flat shading",
        palette=("#0F1115", "#171A21", "#4CC38A", "#6FD7A1", "#9AA4B2", "#E6E8EB"),
        ops=(("bg",),
             ("band", 0.00, 0.66, 1), ("band", 0.66, 1.00, 0),
             ("poly", [(0.10, 1.0), (0.14, 0.86), (0.20, 0.78), (0.27, 0.86), (0.31, 1.0)], 2),
             ("poly", [(0.10, 1.0), (0.20, 0.78), (0.20, 1.0)], 3),
             ("poly", [(0.20, 0.78), (0.27, 0.86), (0.31, 1.0), (0.20, 1.0)], 4),
             ("line", [(0.10, 1.0), (0.14, 0.86), (0.20, 0.78), (0.27, 0.86), (0.31, 1.0)],
                      2, 5),
             ("poly", [(0.52, 1.0), (0.58, 0.80), (0.66, 0.68), (0.75, 0.80), (0.80, 1.0)], 2),
             ("poly", [(0.52, 1.0), (0.66, 0.68), (0.66, 1.0)], 5),
             ("poly", [(0.66, 0.68), (0.75, 0.80), (0.80, 1.0), (0.66, 1.0)], 4),
             ("line", [(0.52, 1.0), (0.58, 0.80), (0.66, 0.68), (0.75, 0.80), (0.80, 1.0)],
                      2, 3),
             ("line", [(0.20, 0.78), (0.20, 1.0)], 1, 5),
             ("line", [(0.66, 0.68), (0.66, 1.0)], 1, 1),
             ("poly", [(0.05, 1.0), (0.08, 0.94), (0.12, 1.0)], 4),
             ("poly", [(0.36, 1.0), (0.39, 0.92), (0.43, 1.0)], 3),
             ("poly", [(0.44, 1.0), (0.46, 0.95), (0.49, 1.0)], 4),
             ("poly", [(0.84, 1.0), (0.87, 0.93), (0.91, 1.0)], 3),
             ("poly", [(0.92, 1.0), (0.95, 0.95), (0.98, 1.0)], 4),
             ("poly", [(0.24, 1.0), (0.26, 0.96), (0.29, 1.0)], 5),
             ("poly", [(0.60, 1.0), (0.62, 0.95), (0.65, 1.0)], 4),
             ("disc", 0.30, 0.30, 0.005, 4), ("disc", 0.55, 0.22, 0.004, 4),
             ("disc", 0.78, 0.34, 0.005, 4), ("disc", 0.12, 0.42, 0.004, 4),
             ("hline", 0.66, 2, 2),
             ("poly", [(0.15, 1.0), (0.17, 0.96), (0.20, 1.0)], 3),
             ("poly", [(0.50, 1.0), (0.52, 0.955), (0.55, 1.0)], 5),
             ("poly", [(0.70, 1.0), (0.72, 0.96), (0.75, 1.0)], 3),
             ("poly", [(0.88, 1.0), (0.90, 0.95), (0.93, 1.0)], 5),
             ("poly", [(0.02, 1.0), (0.04, 0.965), (0.07, 1.0)], 3),
             ("poly", [(0.33, 1.0), (0.35, 0.96), (0.38, 1.0)], 5),
             ("line", [(0.14, 0.86), (0.20, 1.0)], 1, 3),
             ("line", [(0.27, 0.86), (0.20, 1.0)], 1, 1),
             ("line", [(0.58, 0.80), (0.66, 1.0)], 1, 3),
             ("line", [(0.75, 0.80), (0.66, 1.0)], 1, 1),
             ("disc", 0.40, 0.50, 0.004, 4), ("disc", 0.62, 0.44, 0.004, 4),
             ("disc", 0.86, 0.52, 0.004, 4), ("disc", 0.24, 0.18, 0.004, 4),
             ("hline", 0.20, 1, 1)),
    ),
    # f15 — косой дождь над холодным серым полем
    "f15": Scene(
        slug="f15",
        title="f15 rain-streaks",
        note="a few thin diagonal rain streaks over a cool grey gradient field, "
             "sparse and quiet",
        palette=("#171A21", "#232833", "#7CB3FF", "#9AA4B2", "#E6E8EB"),
        ops=(("bg",),
             ("band", 0.00, 0.35, 0), ("band", 0.35, 0.60, 1),
             ("band", 0.60, 0.80, 0), ("band", 0.80, 1.00, 1),
             ("hline", 0.35, 2, 1), ("hline", 0.60, 2, 1),
             *_rain(36, 3, 4, seed=1.0),
             ("disc", 0.20, 0.82, 0.004, 3), ("disc", 0.45, 0.86, 0.004, 3),
             ("disc", 0.70, 0.83, 0.004, 3), ("disc", 0.88, 0.87, 0.004, 3)),
    ),
    # f16 — просторное небо с одной плоской облакой и маленьким шаром-аэростатом
    "f16": Scene(
        slug="f16",
        title="f16 sky-balloon",
        note="vast clean sky gradient in muted dusty lilac and peach with one "
             "single small flat cloud",
        palette=("#0F1115", "#171A21", "#9AA4B2", "#E6E8EB", "#E0B341", "#7CB3FF"),
        ops=(("bg",),
             ("band", 0.00, 0.28, 1), ("band", 0.28, 0.52, 0),
             ("band", 0.52, 0.66, 1), ("band", 0.66, 0.69, 4),
             ("poly", [(0.58, 0.30), (0.72, 0.27), (0.82, 0.31), (0.76, 0.34), (0.62, 0.34)], 2),
             ("poly", [(0.60, 0.335), (0.78, 0.335), (0.74, 0.36), (0.63, 0.36)], 1),
             ("line", [(0.58, 0.30), (0.72, 0.27), (0.82, 0.31)], 2, 3),
             ("disc", 0.36, 0.34, 0.055, 4),
             ("line", [(0.335, 0.295), (0.335, 0.385)], 2, 2),
             ("line", [(0.385, 0.295), (0.385, 0.385)], 2, 2),
             ("poly", [(0.345, 0.42), (0.375, 0.42), (0.372, 0.445), (0.348, 0.445)], 3),
             ("line", [(0.345, 0.39), (0.348, 0.42)], 1, 2),
             ("line", [(0.375, 0.39), (0.372, 0.42)], 1, 2),
             ("disc", 0.36, 0.283, 0.006, 1),
             *_hatch(12, 1, seed=2.0, y0=0.06, y1=0.60),
             ("disc", 0.14, 0.55, 0.004, 2), ("disc", 0.50, 0.60, 0.004, 2),
             ("disc", 0.86, 0.52, 0.004, 2), ("disc", 0.26, 0.16, 0.004, 5),
             ("disc", 0.68, 0.14, 0.004, 5), ("disc", 0.92, 0.44, 0.004, 2),
             ("line", [(0.10, 0.44), (0.30, 0.42), (0.50, 0.44)], 1, 2),
             ("disc", 0.20, 0.30, 0.004, 2), ("disc", 0.80, 0.62, 0.004, 5),
             *_hatch(4, 1, seed=7.0, y0=0.72, y1=0.90)),
    ),
    # f17 — одна линия индиго, входящая снизу слева и начинающая расти
    "f17": Scene(
        slug="f17",
        title="f17 indigo-wave-line",
        note="a single clean indigo line entering low from the left edge beginning "
             "to rise, on pale warm paper background, ukiyo-e inspired but very "
             "sparse",
        palette=("#171A21", "#232833", "#7CB3FF", "#E6E8EB", "#9AA4B2", "#E0B341"),
        ops=(("bg",),
             ("line", [(0.0, 0.74), (0.12, 0.72), (0.24, 0.68), (0.36, 0.62), (0.46, 0.54),
                       (0.54, 0.44), (0.60, 0.34), (0.64, 0.28), (0.665, 0.33), (0.70, 0.42),
                       (0.76, 0.52), (0.84, 0.58), (0.92, 0.60), (1.0, 0.60)], 5, 2),
             ("disc", 0.648, 0.26, 0.010, 3), ("disc", 0.615, 0.30, 0.006, 3),
             ("disc", 0.68, 0.30, 0.005, 3),
             ("ring", 0.648, 0.27, 0.030, 2, 3), ("ring", 0.648, 0.27, 0.045, 1, 4),
             ("line", [(0.05, 0.80), (0.30, 0.76), (0.55, 0.72), (0.80, 0.74), (0.98, 0.72)],
                      2, 4),
             ("line", [(0.05, 0.86), (0.35, 0.83), (0.65, 0.80), (0.95, 0.82)], 2, 4),
             ("disc", 0.84, 0.20, 0.035, 5), ("ring", 0.84, 0.20, 0.055, 2, 3),
             *_star_sky(14, 3, 4, seed=4.0, y_max=0.40, r_min=0.002, r_max=0.004),
             *_glints(10, 0.05, 0.95, 0.66, 0.94, (4, 2), seed=6.0, w=1),
             *_hatch(6, 1, seed=9.0, y0=0.08, y1=0.30)),
    ),
    # f18 — зеркальная вода и дальние дымчатые слои гор с левого края
    "f18": Scene(
        slug="f18",
        title="f18 stone-cairns",
        note="still mirror water with distant hazy mountain layers entering from "
             "the left, no stones, calm dawn light",
        palette=("#0F1115", "#171A21", "#232833", "#9AA4B2", "#7CB3FF", "#E6E8EB"),
        ops=(("bg",),
             ("band", 0.00, 0.47, 0),
             ("hline", 0.47, 3, 5),
             ("band", 0.47, 0.49, 5),
             *_ridge(0.0, 0.78, 0.47, 3, 0.13, 3, seed=2.0, close_y=0.47),
             *_ridge(0.0, 0.58, 0.47, 4, 0.09, 2, seed=4.0, close_y=0.47, highlight=3),
             *_ridge(0.0, 0.40, 0.47, 3, 0.06, 1, seed=6.0, close_y=0.47),
             ("poly", [(0.0, 0.50), (0.18, 0.58), (0.40, 0.52), (0.62, 0.57), (0.80, 0.52),
                       (0.80, 0.49), (0.0, 0.49)], 3),
             ("poly", [(0.0, 0.50), (0.15, 0.55), (0.35, 0.51), (0.55, 0.54), (0.70, 0.50),
                       (0.70, 0.49), (0.0, 0.49)], 4),
             ("hline", 0.49, 2, 5),
             *_glints(14, 0.05, 0.95, 0.52, 0.90, (4, 3, 5), seed=5.0),
             ("hline", 0.56, 1, 5), ("hline", 0.62, 1, 5),
             *_star_sky(6, 5, 3, seed=7.0, y_max=0.28, r_min=0.002, r_max=0.004),
             *_glints(4, 0.10, 0.90, 0.55, 0.85, (4, 5), seed=11.0),
             ("disc", 0.60, 0.20, 0.004, 5), ("disc", 0.80, 0.30, 0.004, 5),
             ("hline", 0.44, 1, 5)),
    ),
    # f19 — полосы сияния входят с левого верхнего угла над тёмным полем снега
    "f19": Scene(
        slug="f19",
        title="f19 aurora-fields",
        note="crisp clean aurora bands entering from the upper left over a flat "
             "dark snow field",
        palette=("#0F1115", "#171A21", "#4CC38A", "#6FD7A1", "#E6E8EB", "#232833"),
        ops=(("bg",),
             ("poly", [(-0.02, 0.06), (0.30, 0.00), (0.52, 0.20), (0.16, 0.26)], 2),
             ("line", [(-0.02, 0.06), (0.30, 0.00), (0.52, 0.20)], 2, 4),
             ("poly", [(0.10, 0.16), (0.42, 0.08), (0.66, 0.32), (0.32, 0.40)], 3),
             ("line", [(0.10, 0.16), (0.42, 0.08), (0.66, 0.32)], 2, 4),
             ("poly", [(0.28, 0.28), (0.56, 0.20), (0.84, 0.42), (0.54, 0.50)], 2),
             ("line", [(0.28, 0.28), (0.56, 0.20), (0.84, 0.42)], 2, 4),
             ("poly", [(0.02, 0.34), (0.26, 0.28), (0.44, 0.48), (0.20, 0.54)], 3),
             ("line", [(0.02, 0.34), (0.26, 0.28), (0.44, 0.48)], 2, 4),
             ("line", [(0.12, 0.04), (0.16, 0.20)], 2, 3),
             ("line", [(0.22, 0.02), (0.26, 0.18)], 2, 3),
             ("line", [(0.32, 0.06), (0.36, 0.24)], 2, 3),
             ("line", [(0.42, 0.10), (0.46, 0.28)], 2, 3),
             ("line", [(0.52, 0.16), (0.56, 0.34)], 2, 3),
             ("line", [(0.62, 0.22), (0.66, 0.40)], 2, 3),
             ("line", [(0.72, 0.30), (0.76, 0.46)], 2, 3),
             ("line", [(0.06, 0.20), (0.10, 0.36)], 2, 3),
             ("band", 0.72, 1.00, 1),
             ("hline", 0.72, 2, 5),
             ("poly", [(0.10, 0.78), (0.30, 0.75), (0.50, 0.78), (0.30, 0.81)], 5),
             ("poly", [(0.55, 0.84), (0.75, 0.81), (0.95, 0.84), (0.75, 0.87)], 5),
             ("poly", [(0.20, 0.90), (0.45, 0.87), (0.70, 0.90), (0.45, 0.93)], 5),
             ("hline", 0.76, 1, 2), ("hline", 0.82, 1, 2), ("hline", 0.88, 1, 2),
             *_star_sky(16, 4, 5, seed=8.0, y_max=0.55)),
    ),
    # f20 — ветка сакуры с левого края и дрейфующие пятилепестковые цветы
    "f20": Scene(
        slug="f20",
        title="f20 blossom-branch",
        note="a few flat five-petal dusty pink cherry blossoms drifting free on a "
             "clean ivory background, airy and sparse",
        palette=("#171A21", "#232833", "#E6E8EB", "#9AA4B2", "#E0B341"),
        ops=(("bg",),
             ("line", [(-0.02, 0.62), (0.18, 0.55), (0.38, 0.58), (0.56, 0.52), (0.72, 0.55)],
                      5, 3),
             ("line", [(0.18, 0.55), (0.26, 0.44), (0.33, 0.38)], 3, 3),
             ("line", [(0.38, 0.58), (0.46, 0.66), (0.52, 0.72)], 3, 3),
             ("line", [(0.56, 0.52), (0.66, 0.44), (0.74, 0.40)], 3, 3),
             *_blossom(0.30, 0.34, 0.028, 2, 4),
             *_blossom(0.52, 0.70, 0.024, 2, 4),
             *_blossom(0.72, 0.38, 0.026, 2, 4),
             ("disc", 0.16, 0.30, 0.006, 3), ("disc", 0.44, 0.24, 0.005, 3),
             ("disc", 0.62, 0.56, 0.006, 2), ("disc", 0.80, 0.48, 0.005, 3),
             ("disc", 0.26, 0.72, 0.005, 2), ("disc", 0.88, 0.62, 0.006, 3),
             ("disc", 0.10, 0.48, 0.004, 3), ("disc", 0.56, 0.16, 0.005, 2),
             ("disc", 0.70, 0.78, 0.004, 3), ("disc", 0.36, 0.84, 0.005, 2),
             *_blossom(0.86, 0.30, 0.020, 2, 4),
             *_blossom(0.12, 0.76, 0.022, 2, 4)),
    ),
    # f21 — силуэт города входит снизу с левого края и угасает вправо
    "f21": Scene(
        slug="f21",
        title="f21 skyline-dusk",
        note="a flat minimal city skyline silhouette entering low from the left "
             "edge under a clean dusk gradient sky",
        palette=("#0F1115", "#171A21", "#232833", "#E0B341", "#E6E8EB", "#9AA4B2"),
        ops=(("bg",),
             ("band", 0.00, 0.18, 0), ("band", 0.18, 0.32, 1), ("band", 0.32, 0.44, 2),
             ("band", 0.44, 0.50, 3),
             ("hline", 0.50, 2, 4),
             *_skyline(10, 0.0, 0.72, 0.50, 0.34, 2, 3, seed=1.0),
             ("band", 0.50, 1.00, 1),
             ("line", [(0.08, 0.50), (0.08, 0.56)], 2, 5),
             ("line", [(0.20, 0.50), (0.20, 0.56)], 2, 5),
             ("line", [(0.32, 0.50), (0.32, 0.56)], 2, 5),
             ("line", [(0.44, 0.50), (0.44, 0.56)], 2, 5),
             ("line", [(0.56, 0.50), (0.56, 0.56)], 2, 5),
             ("line", [(0.68, 0.50), (0.68, 0.56)], 2, 5),
             ("disc", 0.08, 0.565, 0.004, 3), ("disc", 0.20, 0.565, 0.004, 3),
             ("disc", 0.32, 0.565, 0.004, 3), ("disc", 0.44, 0.565, 0.004, 3),
             ("disc", 0.56, 0.565, 0.004, 3), ("disc", 0.68, 0.565, 0.004, 3),
             *_star_sky(5, 4, 5, seed=9.0, y_max=0.16, r_min=0.002, r_max=0.004)),
    ),
    # f22 — выгребенной песок: параллельные борозды, круга нет
    "f22": Scene(
        slug="f22",
        title="f22 zen-enso",
        note="subtly raked sand texture with gentle parallel grooves, no circle, "
             "warm beige tones",
        palette=("#171A21", "#232833", "#E0B341", "#9AA4B2", "#E6E8EB"),
        ops=(("bg",),
             *_grooves(24, 0.12, 0.88, 1, 3),
             ("line", [(0.02, 0.30), (0.25, 0.285), (0.50, 0.30), (0.75, 0.285), (0.98, 0.30)],
                      2, 1),
             ("line", [(0.02, 0.50), (0.25, 0.485), (0.50, 0.50), (0.75, 0.485), (0.98, 0.50)],
                      2, 1),
             ("line", [(0.02, 0.70), (0.25, 0.685), (0.50, 0.70), (0.75, 0.685), (0.98, 0.70)],
                      2, 1),
             ("hline", 0.05, 2, 2), ("hline", 0.95, 2, 2),
             ("hline", 0.17, 2, 1), ("hline", 0.37, 2, 1),
             ("hline", 0.57, 2, 1), ("hline", 0.77, 2, 1),
             ("line", [(0.02, 0.05), (0.02, 0.95)], 2, 2),
             ("line", [(0.98, 0.05), (0.98, 0.95)], 2, 2),
             ("disc", 0.50, 0.05, 0.006, 4), ("disc", 0.50, 0.95, 0.006, 4),
             ("disc", 0.02, 0.50, 0.006, 4), ("disc", 0.98, 0.50, 0.006, 4)),
    ),
    # f23 — одно перо входит с левого верхнего угла и уходит вправо-вниз
    "f23": Scene(
        slug="f23",
        title="f23 drifting-feathers",
        note="one small delicate feather entering from the upper left in a clean "
             "vertical gradient, airy",
        palette=("#0F1115", "#171A21", "#232833", "#E6E8EB", "#9AA4B2", "#7CB3FF"),
        ops=(("bg",),
             ("band", 0.00, 0.22, 1), ("band", 0.22, 0.44, 0), ("band", 0.44, 0.66, 1),
             ("band", 0.66, 0.84, 2), ("band", 0.84, 1.00, 0),
             *_feather(0.13, 0.13, 0.34, math.radians(52), 12, 3, 5),
             *_feather(0.58, 0.55, 0.30, math.radians(50), 8, 3, 5),
             ("disc", 0.30, 0.30, 0.004, 4), ("disc", 0.44, 0.44, 0.004, 4),
             ("disc", 0.60, 0.62, 0.004, 4), ("disc", 0.74, 0.78, 0.004, 4),
             ("disc", 0.82, 0.72, 0.004, 4), ("disc", 0.90, 0.60, 0.004, 5)),
    ),
    # f24 — тёмное ночное море и чистая кромка конуса света с правого края
    "f24": Scene(
        slug="f24",
        title="f24 lighthouse-beam",
        note="dark calm night sea with the clean edge of a light cone entering "
             "from the right, no lighthouse",
        palette=("#0F1115", "#171A21", "#E0B341", "#7CB3FF", "#9AA4B2", "#E6E8EB"),
        ops=(("bg",),
             ("band", 0.62, 1.00, 1),
             ("poly", [(1.02, 0.30), (1.02, 0.52), (0.55, 0.47), (0.60, 0.36)], 2),
             ("line", [(1.02, 0.30), (0.60, 0.36), (0.55, 0.47)], 2, 5),
             ("line", [(1.02, 0.52), (0.62, 0.455), (0.55, 0.47)], 2, 4),
             ("poly", [(0.98, 0.36), (0.98, 0.46), (0.68, 0.435), (0.70, 0.385)], 2),
             ("disc", 0.99, 0.41, 0.045, 2), ("ring", 0.99, 0.41, 0.07, 2, 5),
             ("hline", 0.62, 2, 3),
             ("poly", [(0.62, 0.62), (0.95, 0.62), (0.90, 0.68), (0.66, 0.68)], 2),
             *_glints(12, 0.05, 0.95, 0.66, 0.94, (3, 4), seed=2.0),
             *_star_sky(8, 5, 3, seed=3.0, y_max=0.50),
             ("line", [(0.70, 0.38), (0.90, 0.34)], 1, 5),
             ("line", [(0.68, 0.44), (0.92, 0.48)], 1, 5),
             ("line", [(0.75, 0.41), (0.95, 0.41)], 1, 5),
             *_glints(4, 0.10, 0.90, 0.70, 0.92, (4,), seed=13.0),
             ("disc", 0.20, 0.30, 0.004, 5), ("disc", 0.45, 0.22, 0.004, 5),
             ("line", [(0.30, 0.55), (0.50, 0.53)], 1, 4)),
    ),
    # f25 — зеркальная вода и чёткое отражение дальнего льда с правого края
    "f25": Scene(
        slug="f25",
        title="f25 iceberg-mirror",
        note="mirror-still pale aqua water with a crisp reflection of distant ice "
             "entering from the right, no icebergs yet",
        palette=("#0F1115", "#7CB3FF", "#E6E8EB", "#9AA4B2"),
        ops=(("bg",),
             ("band", 0.00, 0.50, 1),
             ("poly", [(0.66, 0.50), (0.72, 0.40), (0.78, 0.46), (0.84, 0.34), (0.92, 0.44),
                       (1.0, 0.38), (1.0, 0.50)], 3),
             ("line", [(0.66, 0.50), (0.72, 0.40), (0.78, 0.46), (0.84, 0.34), (0.92, 0.44),
                       (1.0, 0.38)], 2, 3),
             ("poly", [(0.66, 0.50), (0.72, 0.60), (0.78, 0.54), (0.84, 0.66), (0.92, 0.56),
                       (1.0, 0.62), (1.0, 0.50)], 3),
             ("line", [(0.66, 0.50), (0.72, 0.60), (0.78, 0.54), (0.84, 0.66), (0.92, 0.56),
                       (1.0, 0.62)], 2, 2),
             ("hline", 0.50, 3, 2),
             ("band", 0.50, 1.00, 0),
             *_glints(18, 0.05, 0.95, 0.54, 0.94, (2, 3), seed=4.0),
             ("poly", [(0.10, 0.46), (0.16, 0.42), (0.22, 0.46)], 3),
             ("poly", [(0.30, 0.44), (0.36, 0.40), (0.42, 0.44)], 3),
             ("disc", 0.20, 0.20, 0.005, 3), ("disc", 0.45, 0.16, 0.004, 3),
             ("disc", 0.70, 0.22, 0.005, 3), ("disc", 0.88, 0.14, 0.004, 3),
             ("hline", 0.58, 1, 2), ("hline", 0.66, 1, 2), ("hline", 0.74, 1, 2),
             *_glints(3, 0.10, 0.90, 0.60, 0.88, (2,), seed=14.0),
             ("hline", 0.82, 1, 2), ("hline", 0.90, 1, 2)),
    ),
    # f26 — гладкий пустынный пол с низкими дюнами с левого края под сумеречным небом
    "f26": Scene(
        slug="f26",
        title="f26 desert-arch",
        note="smooth desert floor with low dunes entering from the left under a "
             "flat dusk sky, no arch yet",
        palette=("#0F1115", "#E0B341", "#E5484D", "#9AA4B2", "#E6E8EB"),
        ops=(("bg",),
             ("band", 0.00, 0.20, 0), ("band", 0.20, 0.36, 2), ("band", 0.36, 0.48, 1),
             ("disc", 0.62, 0.44, 0.045, 1), ("ring", 0.62, 0.44, 0.07, 2, 3),
             ("poly", [(0.0, 1.05), (0.0, 0.60), (0.15, 0.55), (0.35, 0.62), (0.55, 0.58),
                       (0.75, 0.63), (1.0, 0.60), (1.0, 1.05)], 1),
             ("line", [(0.0, 0.60), (0.15, 0.55), (0.35, 0.62), (0.55, 0.58), (0.75, 0.63),
                       (1.0, 0.60)], 3, 3),
             ("poly", [(0.0, 1.05), (0.0, 0.74), (0.20, 0.70), (0.45, 0.75), (0.70, 0.71),
                       (1.0, 0.75), (1.0, 1.05)], 3),
             ("line", [(0.0, 0.74), (0.20, 0.70), (0.45, 0.75), (0.70, 0.71), (1.0, 0.75)],
                      2, 4),
             *_dune_ripples(16, 0.05, 0.95, 0.62, 0.95, 3, seed=12.0),
             ("poly", [(0.30, 0.86), (0.33, 0.82), (0.36, 0.86)], 1),
             ("poly", [(0.66, 0.90), (0.70, 0.85), (0.74, 0.90)], 1),
             ("disc", 0.14, 0.88, 0.005, 3), ("disc", 0.52, 0.84, 0.004, 3),
             ("hline", 0.48, 2, 1),
             *_dune_ripples(6, 0.10, 0.90, 0.66, 0.90, 3, seed=15.0),
             ("disc", 0.30, 0.30, 0.004, 4), ("disc", 0.80, 0.26, 0.004, 4),
             ("hline", 0.54, 1, 3), ("hline", 0.62, 1, 1)),
    ),
    # f27 — тёмная чернильно-зелёная вода и концентрические кольца волн с правого края
    "f27": Scene(
        slug="f27",
        title="f27 koi-ripples",
        note="dark calm ink-green water with thin concentric ripple rings entering "
             "from the right, no fish",
        palette=("#0F1115", "#232833", "#4CC38A", "#6FD7A1", "#9AA4B2"),
        ops=(("bg",),
             ("band", 0.00, 0.30, 1),
             *_ripples(0.92, 0.50, 6, 0.06, 0.075, (2, 3), w=3),
             *_ripples(0.78, 0.34, 4, 0.04, 0.06, (2, 3), w=2),
             *_ripples(0.84, 0.68, 4, 0.04, 0.06, (3, 2), w=2),
             ("disc", 0.40, 0.46, 0.016, 2), ("disc", 0.46, 0.56, 0.014, 3),
             ("disc", 0.34, 0.60, 0.010, 2),
             *_glints(20, 0.05, 0.95, 0.34, 0.92, (4, 2), seed=5.0, w=1),
             ("hline", 0.30, 2, 4)),
    ),
    # f28 — ближняя полоса глубокого соснового леса с левого края, туман между слоями
    "f28": Scene(
        slug="f28",
        title="f28 mist-forest-layers",
        note="the nearest deep pine forest silhouette band entering from the left "
             "with clean mist bands between layers",
        palette=("#0F1115", "#9AA4B2", "#232833", "#171A21", "#E6E8EB"),
        ops=(("bg",),
             ("band", 0.30, 0.34, 1), ("band", 0.48, 0.52, 1), ("band", 0.66, 0.70, 1),
             ("hline", 0.30, 2, 4), ("hline", 0.34, 2, 4),
             ("hline", 0.48, 2, 4), ("hline", 0.52, 2, 4),
             ("hline", 0.66, 2, 4), ("hline", 0.70, 2, 4),
             ("poly", [(0.0, 0.44), (0.10, 0.38), (0.22, 0.42), (0.36, 0.36), (0.50, 0.42),
                       (0.66, 0.38), (0.82, 0.43), (1.0, 0.40), (1.0, 0.48), (0.0, 0.48)], 3),
             ("poly", [(0.0, 0.62), (0.12, 0.55), (0.26, 0.60), (0.42, 0.54), (0.58, 0.60),
                       (0.74, 0.56), (0.90, 0.61), (1.0, 0.58), (1.0, 0.66), (0.0, 0.66)], 3),
             ("poly", [(0.0, 0.86), (0.08, 0.76), (0.18, 0.82), (0.30, 0.74), (0.44, 0.81),
                       (0.58, 0.75), (0.72, 0.82), (0.86, 0.77), (1.0, 0.83), (1.0, 1.0),
                       (0.0, 1.0)], 0),
             ("line", [(0.0, 0.86), (0.08, 0.76), (0.18, 0.82), (0.30, 0.74), (0.44, 0.81),
                       (0.58, 0.75), (0.72, 0.82), (0.86, 0.77), (1.0, 0.83)], 2, 1),
             *_pine_row(5, 0.05, 0.95, 0.30, 0.10, 0.016, 4, seed=2.0),
             *_pine_row(4, 0.10, 0.90, 0.48, 0.12, 0.018, 4, seed=5.0),
             ("hline", 0.20, 2, 3), ("hline", 0.92, 2, 3)),
    ),
    # f29 — зеркальная соляная равнина отражает чистое рассветное небо
    "f29": Scene(
        slug="f29",
        title="f29 salt-mirror-dawn",
        note="mirror-flat salt landscape reflecting a clean pink dawn sky, pure "
             "reflection gradient, no objects",
        palette=("#0F1115", "#E0B341", "#E6E8EB", "#7CB3FF", "#9AA4B2"),
        ops=(("bg",),
             ("band", 0.00, 0.16, 0), ("band", 0.16, 0.30, 4), ("band", 0.30, 0.42, 2),
             ("band", 0.42, 0.50, 1),
             ("hline", 0.50, 4, 3),
             ("band", 0.50, 0.58, 1), ("band", 0.58, 0.70, 2), ("band", 0.70, 0.84, 4),
             ("band", 0.84, 1.00, 0),
             ("hline", 0.56, 1, 3), ("hline", 0.62, 1, 2), ("hline", 0.68, 1, 4),
             ("hline", 0.76, 1, 4), ("hline", 0.86, 1, 2), ("hline", 0.94, 1, 4),
             ("hline", 0.24, 1, 3), ("hline", 0.36, 1, 2), ("hline", 0.44, 1, 3),
             ("hline", 0.10, 1, 2), ("hline", 0.20, 1, 4), ("hline", 0.28, 1, 3),
             ("hline", 0.34, 1, 2), ("hline", 0.40, 1, 4), ("hline", 0.46, 1, 2),
             ("hline", 0.60, 1, 4), ("hline", 0.72, 1, 2), ("hline", 0.80, 1, 4),
             # компенсация «no objects» / «pure reflection gradient»: тонкие линии
             # градиента неба, парами 0.50±d симметрично над и под горизонтом;
             # слот выбран контрастным фоновой полосе; предметных примитивов нет
             ("hline", 0.48, 1, 3), ("hline", 0.52, 1, 3),
             ("hline", 0.42, 1, 4), ("hline", 0.58, 1, 4),
             ("hline", 0.26, 1, 2), ("hline", 0.74, 1, 2),
             ("hline", 0.18, 1, 3), ("hline", 0.82, 1, 3),
             ("hline", 0.12, 1, 4), ("hline", 0.88, 1, 4),
             ("hline", 0.08, 1, 2), ("hline", 0.92, 1, 2)),
    ),
    # f30 — тонкие дуги орбитальных колец с правого края на тёмно-синем фоне
    "f30": Scene(
        slug="f30",
        title="f30 orbit-rings",
        note="thin concentric orbit ring arcs entering from the right edge on a "
             "deep navy background, one tiny satellite dot",
        palette=("#0F1115", "#7CB3FF", "#9AA4B2", "#E6E8EB", "#E0B341"),
        ops=(("bg",),
             ("disc", 0.50, 0.50, 0.030, 3),
             ("ring", 0.50, 0.50, 0.10, 2, 1), ("ring", 0.50, 0.50, 0.17, 3, 2),
             ("ring", 0.50, 0.50, 0.26, 2, 1), ("ring", 0.50, 0.50, 0.36, 4, 3),
             ("ring", 0.50, 0.50, 0.47, 2, 2), ("ring", 0.50, 0.50, 0.58, 3, 1),
             ("ring", 0.50, 0.50, 0.70, 2, 2), ("ring", 0.50, 0.50, 0.82, 4, 3),
             ("ring", 0.50, 0.50, 1.05, 2, 2),
             ("disc", 0.88, 0.30, 0.008, 4),
             ("ring", 0.88, 0.30, 0.020, 2, 4),
             ("disc", 0.68, 0.72, 0.005, 2), ("disc", 0.30, 0.24, 0.005, 2),
             *_star_sky(24, 2, 3, seed=1.0, y_max=0.95, r_min=0.002, r_max=0.005),
             ("ring", 0.50, 0.50, 0.94, 1, 2),
             ("disc", 0.42, 0.80, 0.004, 3), ("disc", 0.16, 0.56, 0.004, 2)),
    ),
}

_HEX = re.compile(r"#[0-9A-F]{6}")

# Гайды стыков (спека §3): какие элементы «входят с края» — прямо из промптов
# prompts.txt; отдаётся агенту через MCP вместе с путём к SVG и палитрой.
PANEL_GUIDES: dict[str, tuple[str, ...]] = {
    "f01": ("линия горизонта — правый край", "силуэт гор — на линии горизонта"),
    "f02": (),
    "f03": (),
    "f04": (),
    "f05": ("линии topo — левый край", "линии topo — угасают к правому краю"),
    "f06": ("слои бумаги — левый край, по диагонали",),
    "f07": ("кремовая зона — правый край", "синяя зона — левый край"),
    "f08": ("линия туши — левый край", "линия туши — уходит к правому краю"),
    "f09": ("горизонт — левый край",),
    "f10": ("сетка точек — угасает к правому краю",),
    "f11": ("изгиб дюны — левый край", "изгиб дюны — уходит к правому краю"),
    "f12": ("стебли пшеницы — левый край", "стебли пшеницы — уходят к правому краю"),
    "f13": ("полоса горизонта — правый край", "полоса горизонта — левый край"),
    "f14": ("камни — нижний край",),
    "f15": (),
    "f16": (),
    "f17": ("линия волны — левый край", "линия волны — уходит к правому краю"),
    "f18": ("слои гор — левый край",),
    "f19": ("полосы сияния — верхний левый угол",),
    "f20": ("ветка сакуры — левый край",),
    "f21": ("силуэт города — левый край", "силуэт города — угасает к правому краю"),
    "f22": (),
    "f23": ("перо — левый верхний угол", "перо — уходит к правому нижнему углу"),
    "f24": ("конус света — правый край",),
    "f25": ("отражение льда — правый край",),
    "f26": ("дюны — левый край",),
    "f27": ("кольца волн — правый край",),
    "f28": ("полоса леса — левый край",),
    "f29": (),
    "f30": ("дуги колец — правый край",),
}


# Форма примитива: сколько полей ждёт каждый примитив и какие из них — индексы палитры.
# Реестр правится руками, поэтому дефект записи ловится на импорте, а не в момент рендера.
_ARITY = {"bg": 1, "disc": 5, "ring": 6, "band": 4, "hline": 4, "poly": 3, "line": 4, "dots": 6}
_COLOR_SLOT = {"bg": (), "disc": (4,), "ring": (5,), "band": (3,),
               "hline": (3,), "poly": (2,), "line": (3,), "dots": (3, 5)}
_MIN_DOT_STEP = 64          # мелкий шаг раздувает кадр до сотен тысяч кругов


def _validate() -> None:
    """Валидация реестра при импорте: дефект записи — отказ SceneError вслух."""
    for slug, sc in SCENES.items():
        if sc.slug != slug:
            raise SceneError(f"{slug}: слаг записи {sc.slug!r} не совпадает с ключом")
        if not sc.title.strip() or not sc.note.strip():
            raise SceneError(f"{slug}: пустой title или note")
        if slug not in sc.title:
            raise SceneError(f"{slug}: title не содержит слаг")
        if len(sc.palette) < 2:
            raise SceneError(f"{slug}: палитра из {len(sc.palette)} цветов, нужен фон и акцент")
        if len(set(sc.palette)) != len(sc.palette):
            raise SceneError(f"{slug}: дубликат цвета в палитре")
        for hx in sc.palette:
            if not _HEX.fullmatch(hx):
                raise SceneError(f"{slug}: {hx} не валидный hex")
        if not sc.ops:
            raise SceneError(f"{slug}: нет ни одного примитива — пустой кадр не рисуем")
        for op in sc.ops:
            if not op:
                raise SceneError(f"{slug}: пустой примитив — запись реестра неполна")
            kind = op[0]
            if kind not in _ARITY:
                raise SceneError(f"{slug}: примитив {op!r} не предусмотрен реестром")
            if len(op) != _ARITY[kind]:
                raise SceneError(f"{slug}: примитив {kind} ждёт {_ARITY[kind]} полей, "
                                 f"получено {len(op)}")
            for slot in _COLOR_SLOT[kind]:
                k = op[slot]
                if not isinstance(k, int) or not 0 <= k < len(sc.palette):
                    raise SceneError(f"{slug}: примитив {kind} ссылается на цвет {k}, "
                                     f"а в палитре {len(sc.palette)} цветов")
            if kind == "dots" and op[1] < _MIN_DOT_STEP:
                raise SceneError(f"{slug}: dots с шагом {op[1]} < {_MIN_DOT_STEP}: "
                                 "сетка раздувает кадр до сотен тысяч кругов")


_validate()


def _check(desk) -> None:
    """Стол обязан быть из трёх панелей, и каждая — внутри холста.

    Проверяются границы, а не сумма площадей: сумма ловит только избыток и молча
    пропускает выход Rect'а за холст, при котором кроп вернул бы чёрные поля.
    """
    if len(desk.panels) != 3:
        raise VectorGeometryError(
            f"векторный холст рассчитан на три панели, получено {len(desk.panels)}")
    if (desk.canvas_w, desk.canvas_h) != (CANVAS_W, CANVAS_H):
        raise VectorGeometryError(
            f"векторный холст {CANVAS_W}×{CANVAS_H}, стол пришёл "
            f"{desk.canvas_w}×{desk.canvas_h}: Rect'ы панелей не совпали бы "
            "с габаритами SVG, кроп срезал бы чужую область")
    for p in desk.panels:
        x, y, w, h = p.canvas
        if x < 0 or y < 0 or x + w > desk.canvas_w or y + h > desk.canvas_h:
            raise VectorGeometryError(
                f"прямоугольник панели {p.name} {(x, y, w, h)} выходит за холст "
                f"{desk.canvas_w}×{desk.canvas_h}: кроп вернул бы чёрные поля, "
                "геометрия разошлась с тем, на чём рисовался SVG")


def _frac(v: float, what: str) -> float:
    if not -1.0 <= v <= 2.0:
        raise SceneError(f"координата {what}={v} вне долей холста (-1…2): "
                         "пресет написан неверно, кадр не рисуем")
    return v


def _x(f): return round(_frac(f, "x") * CANVAS_W, 2)
def _y(f): return round(_frac(f, "y") * CANVAS_H, 2)
def _r(f): return round(_frac(f, "r") * CANVAS_H, 2)


def _emit(op, pal):
    kind = op[0]
    if kind == "bg":
        return f'<rect x="0" y="0" width="{CANVAS_W}" height="{CANVAS_H}" fill="{pal[0]}"/>'
    if kind == "disc":
        _, cx, cy, r, k = op
        return f'<circle cx="{_x(cx)}" cy="{_y(cy)}" r="{_r(r)}" fill="{pal[k]}"/>'
    if kind == "ring":
        _, cx, cy, r, w, k = op
        return (f'<circle cx="{_x(cx)}" cy="{_y(cy)}" r="{_r(r)}" fill="none" '
                f'stroke="{pal[k]}" stroke-width="{w}"/>')
    if kind == "band":
        _, y0, y1, k = op
        return (f'<rect x="0" y="{_y(y0)}" width="{CANVAS_W}" '
                f'height="{_y(y1) - _y(y0)}" fill="{pal[k]}"/>')
    if kind == "hline":
        _, y, w, k = op
        return (f'<rect x="0" y="{_y(y) - w // 2}" width="{CANVAS_W}" '
                f'height="{w}" fill="{pal[k]}"/>')
    if kind == "poly":
        _, pts, k = op
        d = " ".join(f"{_x(px)},{_y(py)}" for px, py in pts)
        return f'<polygon points="{d}" fill="{pal[k]}"/>'
    if kind == "line":
        _, pts, w, k = op
        d = " ".join(f"{_x(px)},{_y(py)}" for px, py in pts)
        return (f'<polyline points="{d}" fill="none" stroke="{pal[k]}" '
                f'stroke-width="{w}" stroke-linecap="round" stroke-linejoin="round"/>')
    if kind == "dots":
        _, step, r, k, n_acc, k2 = op
        out = []
        cols, rows = max(2, int(CANVAS_W / step)), max(2, int(CANVAS_H / step))
        for iy in range(rows):
            for ix in range(cols):
                accent = n_acc > 0 and (ix * 7 + iy * 13) % (cols * rows) < n_acc
                out.append(f'<circle cx="{_x((ix + 0.5) / cols)}" cy="{_y((iy + 0.5) / rows)}" '
                           f'r="{_r(r)}" fill="{pal[k2 if accent else k]}"/>')
        return "".join(out)
    raise SceneError(f"примитив {op!r} не предусмотрен реестром")


def _vjit(seed: int, idx: int, slot: int, amp: float) -> float:
    """Джиттер поля примитива idx от seed: [-amp, +amp), слот различает поля."""
    return (_jit(idx * 7919 + slot, seed) - 0.5) * 2.0 * amp


def _variant_ops(ops, seed: int):
    """Seed-вариант кадра: малый джиттер координат и радиусов; сюжет, палитра и число примитивов сохраняются."""
    out = []
    for idx, op in enumerate(ops):
        kind = op[0]
        if kind == "bg":
            out.append(op)
        elif kind in ("disc", "ring"):
            cx = op[1] + _vjit(seed, idx, 1, 0.012)
            cy = op[2] + _vjit(seed, idx, 2, 0.012)
            r = op[3] * (1.0 + _vjit(seed, idx, 3, 0.12))
            out.append((kind, cx, cy, r) + op[4:])
        elif kind == "band":
            dy = _vjit(seed, idx, 1, 0.010)
            out.append((kind, op[1] + dy, op[2] + dy, op[3]))
        elif kind == "hline":
            out.append((kind, op[1] + _vjit(seed, idx, 1, 0.008), op[2], op[3]))
        elif kind in ("poly", "line"):
            pts = tuple(
                (px + _vjit(seed, idx, 10 + j * 2, 0.008),
                 py + _vjit(seed, idx, 11 + j * 2, 0.008))
                for j, (px, py) in enumerate(op[1])
            )
            out.append((kind, pts) + op[2:])
        elif kind == "dots":
            r = op[2] * (1.0 + _vjit(seed, idx, 1, 0.12))
            out.append((kind, op[1], r, op[3], op[4], op[5]))
        else:
            raise SceneError(f"примитив {kind!r} не имеет seed-варианта: реестр нужно расширить")
    return out


def build_svg(slug: str, desk, seed: int = 0) -> str:
    """SVG-источник истины: один холст 4024×1920, палитра сюжета, примитивы пресета.

    seed=0 — реестровый кадр байт-в-байт; seed≠0 — вариант с джиттером координат.
    Фолбэка нет: неизвестный слаг и стол не из трёх панелей — отказ вслух (спека §5).
    """
    scene = SCENES.get(slug)
    if scene is None:
        raise SceneError(f"сюжет {slug!r} не найден в реестре из 30 (доступны f01…f30)")
    _check(desk)
    ops = scene.ops if seed == 0 else _variant_ops(scene.ops, seed)
    body = "".join(_emit(op, scene.palette) for op in ops)
    count = body.count("<")
    if count < 4:
        raise SceneError(f"сюжет {slug!r} не содержит примитивов — пустой кадр не рисуем")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_W}" height="{CANVAS_H}" '
            f'viewBox="0 0 {CANVAS_W} {CANVAS_H}" data-wallgen-style="{slug}" '
            f'data-primitives="{count}">{body}</svg>')


def primitive_count(svg_text: str) -> int:
    head = svg_text.split(">", 1)[0]
    return int(head.split('data-primitives="')[1].split('"')[0])
