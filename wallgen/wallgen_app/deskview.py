"""Стойка: как измеренный стол превращается в прямоугольники на экране.

Модуль ничего не знает про GTK — только миллиметры на вход, пиксели на выход, —
поэтому проверяется без дисплея. Порядок цифр скопирован из `tools/wallfit-desk.html`:
масштаб считается по свободной площади (`view - PAD`), панель ставится по `mm_rect`,
а не по прямоугольнику канвы. Второй источник миллиметров здесь запрещён: их даёт
`wallfit probe`, и только он.
"""

from __future__ import annotations

from dataclasses import dataclass

from .wallfit import Desk

RAIL_W = 340          # ширина левого рельса, как `grid-template-columns:340px`
PAD = 34              # воздух вокруг стола: по 17 px с каждой стороны
FOLD_MAX_W = 1080     # при этой ширине и уже — одна колонка (`@media (max-width:1080px)`)
STAGE_MIN_H = 180     # минимум холста: `#stage { grid-template-rows: minmax(180px,1fr) auto }`


@dataclass(frozen=True)
class View:
    """Отображение миллиметров стола в пиксели стадии."""

    scale: float
    ox: float
    oy: float

    def x(self, mm: float) -> float:
        return self.ox + mm * self.scale

    def y(self, mm: float) -> float:
        return self.oy + mm * self.scale


@dataclass(frozen=True)
class Box:
    """Панель на стадии: габарит стекла, кроп из полотна обоев, толщина рамки."""

    name: str
    x: float
    y: float
    w: float
    h: float
    crop: tuple[int, int, int, int]
    bezel: float


def fit_mm(desk: Desk, view_w: int, view_h: int) -> View:
    """Стол целиком в стадии, с паддингом, по центрам обеих осей."""
    scale = min((view_w - PAD) / desk.width_mm, (view_h - PAD) / desk.height_mm)
    scale = max(scale, 0.0)
    return View(
        scale=scale,
        ox=(view_w - desk.width_mm * scale) / 2 - desk.left_mm * scale,
        oy=(view_h - desk.height_mm * scale) / 2 - desk.top_mm * scale,
    )


def panel_boxes(desk: Desk, view: View) -> list[Box]:
    """`mm_rect` — стекло; рамка лежит снаружи этого габарита."""
    return [
        Box(
            name=panel.name,
            x=view.x(panel.mm_rect[0]),
            y=view.y(panel.mm_rect[1]),
            w=panel.mm_rect[2] * view.scale,
            h=panel.mm_rect[3] * view.scale,
            crop=panel.canvas,
            bezel=panel.bezel_mm * view.scale,
        )
        for panel in desk.panels
    ]


def is_folded(width: int) -> bool:
    return width <= FOLD_MAX_W


def rail_height(view_h: int) -> int:
    """Полоса рельса на складке: треть высоты (`minmax(0,1fr)` против `minmax(0,2fr)`).

    Фloor здесь нарочно нет: request в GTK — это минимум, а с минимумом окно
    перестало бы ужиматься ниже текущей высоты.
    """
    return max(view_h // 3, 0)
