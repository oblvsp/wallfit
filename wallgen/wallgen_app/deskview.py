"""Стойка: как измеренный стол превращается в прямоугольники на экране.

Модуль ничего не знает про GTK — только миллиметры на вход, пиксели на выход, —
поэтому проверяется без дисплея. Порядок цифр скопирован из `tools/wallfit-desk.html`:
масштаб считается по свободной площади (`view - PAD`), панель ставится по `mm_rect`,
а не по прямоугольнику канвы. Второй источник миллиметров здесь запрещён: их даёт
`wallfit probe`, и только он.
"""

from __future__ import annotations

import math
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
    """Полоса рельса на складке: половина высоты окна.

    В оболочке это `minmax(0,1fr)` против `minmax(0,2fr)` — треть, но там в рельсе
    только поля кадра. Здесь к ним добавился закреплённый список обоев: в трети
    полосы на режим оставалось ~90 px, то есть две строки полей.

    Фloor здесь нарочно нет: request в GTK — это минимум, а с минимумом окно
    перестало бы ужиматься ниже текущей высоты.
    """
    return max(view_h // 2, 0)


# ---------------------------------------------------------------------------
# Кадр: окно стола на фотографии


SNAP_MM = 3.0  # радиус магнита, `const SNAP_MM = 3`
WHEEL_RATE = 0.0012   # `Math.exp(-e.deltaY * 0.0012)` из оболочки
WHEEL_NOTCH = 100.0   # px прокрутки в одном шаге колеса, типовое значение браузера


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class CropView:
    """Кадр относительно стола.

    `x_px` — координата фотографии, попадающая в левый верхний угол стола;
    `mm_per_px` — сколько миллиметров стола даёт один пиксель кадра.
    """

    mm_per_px: float
    x_px: float
    y_px: float

    def pan(self, dx_mm: float, dy_mm: float) -> "CropView":
        """Тяга на `dx_mm` вправо уводит кадр влево: стол стоит, кадр едет."""
        return CropView(
            self.mm_per_px,
            self.x_px - dx_mm / self.mm_per_px,
            self.y_px - dy_mm / self.mm_per_px,
        )

    def zoom_at(self, factor: float, rel_mm_x: float, rel_mm_y: float) -> "CropView":
        """Масштаб вокруг точки стола: `rel_mm` — миллиметры от левого верха стола."""
        if factor <= 0:
            return self
        mpp = self.mm_per_px * factor
        return CropView(
            mpp,
            self.x_px + rel_mm_x / self.mm_per_px - rel_mm_x / mpp,
            self.y_px + rel_mm_y / self.mm_per_px - rel_mm_y / mpp,
        )

    def src_rect(self, desk: Desk, panel) -> Rect:
        """Окно источника панели в пикселях кадра — то, что из него вырезают."""
        inv = 1.0 / self.mm_per_px
        return Rect(
            self.x_px + (panel.mm_rect[0] - desk.left_mm) * inv,
            self.y_px + (panel.mm_rect[1] - desk.top_mm) * inv,
            panel.mm_rect[2] * inv,
            panel.mm_rect[3] * inv,
        )

    def photo_rect(self, desk: Desk, img_w: int, img_h: int) -> Rect:
        """Тот же прямоугольник, но в миллиметрах стола: что кадр накрывает."""
        return Rect(
            desk.left_mm - self.x_px * self.mm_per_px,
            desk.top_mm - self.y_px * self.mm_per_px,
            img_w * self.mm_per_px,
            img_h * self.mm_per_px,
        )

    def snap(self, desk: Desk, img_w: int, img_h: int,
             tol_mm: float = SNAP_MM) -> "CropView":
        """Магнит краёв кадра к краям панелей, как `snap()` в оболочке."""
        inv = 1.0 / self.mm_per_px
        tol = tol_mm * inv

        def run(cur: float, length: int, base: float, i: int, w: int) -> float:
            offs = []
            for p in desk.panels:
                offs.append((p.mm_rect[i] - base) * inv)
                offs.append((p.mm_rect[i] + p.mm_rect[w] - base) * inv)
            best = None
            for off in offs:
                for edge in (0, length):
                    cand = edge - off
                    d = cand - cur
                    if abs(d) <= tol and (best is None or abs(d) < best[0]):
                        best = (abs(d), cand)
            return cur if best is None else best[1]

        return CropView(
            self.mm_per_px,
            run(self.x_px, img_w, desk.left_mm, 0, 2),
            run(self.y_px, img_h, desk.top_mm, 1, 3),
        )

    def to_fields(self) -> dict:
        """Три числа кадра как флаги `wallfit fit`: масштаб, фокус 0,0 и сдвиг в мм.

        Порядок цифр — из оболочки: масштаб печатается шестью знаками, а `shift`
        считается уже по напечатанному масштабу, иначе рецепт и превью разошлись
        бы на долю пикселя.
        """
        printed = float(f"{self.mm_per_px:.6f}")
        return {
            "mm_per_px": f"{printed:.6f}",
            "focus": "0,0",
            "shift": f"{_mm3(self.x_px * printed)},{_mm3(self.y_px * printed)}",
        }


def _mm3(value: float) -> str:
    """Миллиметры как в оболочке: три знака, а «минус ноль» — просто ноль."""
    rounded = round(value * 1000) / 1000
    return f"{0 if rounded == 0 else rounded:.3f}"


def worst_px_per_mm(desk: Desk) -> float:
    """Самый плотный монитор стола: по нему считается режим 1:1."""
    values = [v for panel in desk.panels for v in panel.px_per_mm if math.isfinite(v)]
    return max(values) if values else 1.0


def _centered(desk: Desk, mm_per_px: float, img_w: int, img_h: int) -> CropView:
    return CropView(
        mm_per_px,
        (img_w - desk.width_mm / mm_per_px) / 2,
        (img_h - desk.height_mm / mm_per_px) / 2,
    )


def fit_cover(desk: Desk, img_w: int, img_h: int) -> CropView:
    """Кадр закрывает весь стол, лишнее обрезается."""
    return _centered(desk, max(desk.width_mm / img_w, desk.height_mm / img_h),
                     img_w, img_h)


def fit_contain(desk: Desk, img_w: int, img_h: int) -> CropView:
    """Кадр целиком внутри стола: панели вне него движок не накроет."""
    return _centered(desk, min(desk.width_mm / img_w, desk.height_mm / img_h),
                     img_w, img_h)


def one_to_one(desk: Desk) -> CropView:
    """Пиксель кадра = пиксель экрана самого плотного монитора, без смещения."""
    return CropView(1.0 / worst_px_per_mm(desk), 0.0, 0.0)


def wheel_step(notches: float) -> float:
    """Множитель мм/px от шага колеса: вниз (+1) — отдаляем, вверх (−1) — приближаем.

    GTK вместо `deltaY` отдаёт направление, поэтому шаг считается в «щелчках», а
    пиксели прокрутки подставлены типовые: иначе колесу в окне пришлось бы знать,
    сколько пикселей прокрутки назначает браузер, и масштаб расходился бы с макетом.
    """
    return math.exp(notches * WHEEL_NOTCH * WHEEL_RATE)


def _num(text: object) -> float | None:
    try:
        value = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _pair(text: object) -> tuple[float, float] | None:
    """`"0.5,0.4"` → пара; битая форма — None, потому что поле печатает человек."""
    parts = str(text or "").replace(" ", "").split(",")
    if len(parts) != 2:
        return None
    a, b = _num(parts[0]), _num(parts[1])
    return None if a is None or b is None else (a, b)


def crop_from_fields(desk: Desk, img_w: int, img_h: int, mm_per_px: str = "",
                     focus: str = "", shift: str = "") -> CropView:
    """Кадр из трёх полей секции «кадр» — тех же чисел, что печатает `to_fields`.

    Порядок — как в `desk_fit` (`src/fit.rs:241`): сначала якорь `u·(img − окно)`,
    поверх него сдвиг в миллиметрах стола. Пустой фокус = центр, это `--gravity
    center` по умолчанию; напечатанный же рецепт всегда несёт `--focus 0,0`, так что
    «пусто» и «0,0» дают разные окна — нарочно, иначе секция не воспроизвела бы
    то, что рисует стадия. Доля вне `[0,1]` — мусор: CLI на неё отдаёт rc 3.
    """
    mpp = _num(mm_per_px)
    if mpp is None or mpp <= 0:
        return fit_cover(desk, img_w, img_h)
    anchor = _pair(focus)
    if anchor is None or not all(0.0 <= uv <= 1.0 for uv in anchor):
        anchor = (0.5, 0.5)
    offs = _pair(shift) or (0.0, 0.0)
    w_px, h_px = desk.width_mm / mpp, desk.height_mm / mpp
    return CropView(
        mpp,
        anchor[0] * (img_w - w_px) + offs[0] / mpp,
        anchor[1] * (img_h - h_px) + offs[1] / mpp,
    )
