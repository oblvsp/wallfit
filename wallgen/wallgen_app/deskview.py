"""Стойка: как измеренный стол превращается в прямоугольники на экране.

Модуль ничего не знает про GTK — только миллиметры на вход, пиксели на выход, —
поэтому проверяется без дисплея. Порядок цифр скопирован из `tools/wallfit-desk.html`:
масштаб считается по свободной площади (`view - PAD`), панель ставится по `mm_rect`,
а не по прямоугольнику канвы. Второй источник миллиметров здесь запрещён: их даёт
`wallfit probe`, и только он.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path

from .wallfit import Desk, PanelDesk

RAIL_W = 340          # ширина левого рельса, как `grid-template-columns:340px`
RAIL_PAD = 16         # симметричное поле блока инструментов внутри рельса (28.11, п. 1)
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
    """Полоса рельса на складке: треть высоты окна, как `minmax(0,1fr)` против
    `minmax(0,2fr)` в макете.

    Половина нужна была ровно на одну вещь — закреплённый внизу список обоев
    (замер 28.11.2026: в 299 px полосы на поля режима оставалось ~90 px). С правки
    п. 1 библиотека живёт в списке шапки, и трети снова хватает: страница режима
    прокручивается целиком, полоса задаёт только начальную пропорцию.

    Floor здесь нарочно нет: request в GTK — это минимум, а с минимумом окно
    перестало бы ужиматься ниже текущей высоты.
    """
    return max(view_h // 3, 0)


# ---------------------------------------------------------------------------
# Сантиметр и ось деки (правка владельца 28.11, вечер: п. 1 и п. 2)


def central_panel(desk: Desk) -> PanelDesk:
    """Панель, центр которой ближе всех к середине стола по горизонтали.

    «Монитор по центру» — это про стекло, а не про порядок в `probe --json` и не
    про primary: на собранном столе так выходит DP-2, и именно по его стеклу
    владелец отмеряет сантиметры линейкой.
    """
    mid = desk.left_mm + desk.width_mm / 2
    return min(desk.panels, key=lambda p: abs(p.mm_rect[0] + p.mm_rect[2] / 2 - mid))


def cm_px(desk: Desk) -> float:
    """Пикселей в одном физическом сантиметре: правка п. 1 отмеряет поля линейкой.

    Аппаратные 96 dpi здесь запрещены — они дают 3,78 px/мм вместо измеренных
    3,21 px/мм, и «1 см от края» превратился бы в 27 px.
    """
    return central_panel(desk).px_per_mm[0] * 10.0


# До первого `probe` окно не знает, сколько в столе пикселей на сантиметр, а поля
# обязаны быть с первой отрисовки: это зафиксированное число макета (`:root{--cm:32px}`),
# а не вывод из 96 dpi.
CM_DEFAULT = 32


def deck_margins(stage_w: int, axis: float) -> tuple[int, int]:
    """Поля деки, при которых её центр встанет на ось: (левое, правое).

    `margin-left:var(--axis); transform:translateX(-50%)` в CSS GTK повторить не
    может, но центр остаётся тот же: ребёнок с `halign=CENTER` занимает середину
    полосы `[start, w - end]`, то есть `(start + w - end) / 2 == axis` по
    построению и не зависит от собственной ширины. Отрицательного поля нет — при
    оси вне стадии дека встанет к ближнему краю.
    """
    skew = int(round(2 * axis - stage_w))
    return (skew, 0) if skew >= 0 else (0, -skew)


def deck_axis_x(stage_w: int, stage_h: int, desk: Desk) -> float:
    """Ось деки: центрального монитора в координатах стадии (правка п. 2)."""
    panel = central_panel(desk)
    view = fit_mm(desk, stage_w, stage_h)
    return view.x(panel.mm_rect[0] + panel.mm_rect[2] / 2)


# ---------------------------------------------------------------------------
# Кадр: окно стола на фотографии


SNAP_MM = 8.0  # радиус магнита, `const SNAP_MM = 8` (правка владельца 28.11)
WHEEL_RATE = 0.0012   # `Math.exp(-e.deltaY * 0.0012)` из оболочки
WHEEL_NOTCH = 100.0   # px прокрутки в одном шаге колеса, типовое значение браузера


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float


@dataclass(frozen=True)
class SnapMark:
    """Край панели, к которому встал кадр: `{ axis, mm }` из `snap()` оболочки."""

    axis: str
    mm: float


@dataclass(frozen=True)
class Snap:
    """Результат магнита — кадр и его метки, как `{ xPx, yPx, marks }` в макете."""

    view: "CropView"
    marks: tuple[SnapMark, ...]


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
             tol_mm: float = SNAP_MM) -> Snap:
        """Магнит краёв кадра к краям панелей, как `snap()` в оболочке.

        Метки — координаты тех краёв в миллиметрах стола, к которым кадр встал:
        оболочка рисует по ним линию (`for (const m of S.snapMark)`), и число
        печатается двумя знаками, как её `toFixed(2)`.
        """
        inv = 1.0 / self.mm_per_px
        tol = tol_mm * inv
        marks = []

        def run(cur: float, length: int, base: float, i: int, w: int,
                axis: str) -> float:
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
                        best = (abs(d), cand, off)
            if best is None:
                return cur
            marks.append(SnapMark(axis, float(f"{best[2] * self.mm_per_px + base:.2f}")))
            return best[1]

        return Snap(
            CropView(
                self.mm_per_px,
                run(self.x_px, img_w, desk.left_mm, 0, 2, "x"),
                run(self.y_px, img_h, desk.top_mm, 1, 3, "y"),
            ),
            tuple(marks),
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


def edges_view(desk: Desk, img_w: int, img_h: int) -> CropView:
    """Кадр по краям стола (правка владельца 28.11.2026, п. 8).

    Левый край левого монитора встаёт на нулевую колонку фотографии, правый край
    правого — на последнюю: вся ширина кадра уходит в ширину стола. По высоте окно
    центрируется. Сверхшироких кадров это не касается: там при масштабе по краям
    окно высотой `desk.height_mm / mpp` больше самой фотографии, поэтому дефолт
    откатывается к cover — накрыть стол важнее, чем держать края по панелям.
    """
    by_edge = desk.width_mm / img_w
    mpp = max(by_edge, fit_cover(desk, img_w, img_h).mm_per_px)
    win_w, win_h = desk.width_mm / mpp, desk.height_mm / mpp
    return CropView(mpp, 0.0 if mpp == by_edge else (img_w - win_w) / 2,
                    (img_h - win_h) / 2)


OUTSIDE = "вне кадра"   # то же слово в подписи панели и в строке состояния
COVERED = "covered"   # `const COVERED` (524) — то же слово, что поле `covered` в `fit --json`
GOOD_VERDICT = "стол накрывается кадром"
# Слова вердикта живут рядом с самим вердиктом: окно печатает их, не переформулируя,
# иначе строка состояния, тултип кнопки и таблица разъедутся при первой правке.
RC_EMPTY = "rc — кадр не загружен"        # пустое состояние `#rc` из разметки (329)
NO_FRAME = "кадр не загружен"             # `btn.title` без кадра (1016)
NO_FILE = "rc 8: на этом масштабе файла нет — кнопка не сохраняет"
RC8_NOTE = ("при rc 8 кнопка выключена: файл пишет только команда из блока "
            "«экспорт», когда стол накрыт")


def save_tip(canvas: str) -> str:
    return f"сохранить PNG {canvas} в папку, которую вы выберете"


def display_path(path: str) -> str:
    """Домашний префикс сворачивается в `~`: окно публикует кадр для рецензии,
    и абсолютный путь автора не должен читаться ни в байте отчёта, ни в пикселе
    (рецензия 30.11, §10.1). За окном home остаётся как есть — он не приватный.
    """
    home = os.path.expanduser("~")
    if path == home:
        return "~"
    if path.startswith(home + os.sep):
        return "~" + path[len(home):]
    return path


def slice_note(canvas: str, name: str, target: str) -> str:
    """Строка `#saveNote` при rc 0: адрес сохранения в `~`-форме."""
    return f"PNG {canvas} · {name} → {display_path(target)}"
MAX_UPSCALE = 2.0     # `const MAX_UPSCALE = 2.0` в макете — потолок `--allow-upscale`
COVER_TOL_PX = 0.5    # полпикселя допуска, как в `fit::desk_fit`
THUMB_W, THUMB_H = 160, 90    # `<canvas id="thumb" width="160" height="90">`


def upscale(desk: Desk, crop: CropView) -> float:
    """Во сколько раз источник растянется на самом плотном мониторе стола."""
    return crop.mm_per_px * worst_px_per_mm(desk)


SIDES = ("left", "right", "top", "bottom")


def missing(rect: Rect, img_w: int, img_h: int, mm_per_px: float,
            tol_px: float = COVER_TOL_PX) -> tuple[tuple[str, float], ...]:
    """`missing()` макета (509): какие стороны окна источника высунулись за кадр.

    Порядок — left, right, top, bottom: его же печатают строка состояния и
    таблица, поэтому вторая партия «своих» порядков в окне не нужна.
    """
    tol = tol_px * mm_per_px
    out = []
    for side, mm in (("left", -rect.x * mm_per_px),
                     ("right", (rect.x + rect.w - img_w) * mm_per_px),
                     ("top", -rect.y * mm_per_px),
                     ("bottom", (rect.y + rect.h - img_h) * mm_per_px)):
        if mm > tol:
            out.append((side, mm))
    return tuple(out)


@dataclass(frozen=True)
class PanelPlan:
    """Панель глазами вердикта: окно источника, дырки и слово о накрытии."""

    name: str
    mm: tuple[float, float, float, float]
    canvas: tuple[int, int]
    src: Rect
    missing: tuple[tuple[str, float], ...]
    covered: bool


@dataclass(frozen=True)
class Summary:
    """`summary(v, img)` макета (780) — всё, чем платит кадр за размер стола."""

    plan: tuple[PanelPlan, ...]
    desk_rect: Rect
    upscale: float
    mm_per_px: float
    outside_share: float
    cut_share: float
    sides: tuple[tuple[str, float], ...]
    stamp: tuple[int, int]


def panel_plan(desk: Desk, crop: CropView, img_w: int, img_h: int,
               tol_px: float = COVER_TOL_PX) -> list[PanelPlan]:
    """`panelPlan(v, img)`: окно источника каждой панели и его дырки в кадре."""
    out = []
    for p in desk.panels:
        src = crop.src_rect(desk, p)
        gap = missing(src, img_w, img_h, crop.mm_per_px, tol_px)
        out.append(PanelPlan(p.name, tuple(p.mm_rect), tuple(p.canvas), src, gap,
                             not gap))
    return out


def _px_count(px: float) -> int:
    """Сколько пикселей источника занимает стол, без лишнего от округления поля.

    Макет считает `Math.ceil` (591) по масштабу полной точности, а окно читает
    масштаб из поля — шестью знаками (`to_fields`). Потеря 4-го знака на 1203 мм
    даёт 2304.0018 вместо 2304.0, и «голый» ceil показывает стол на пиксель шире
    файла (замер рецензента 29.11: 2305×1016 и 641×282 против 2304 и 640).
    Относительный допуск в миллионный снимает ровно эту потерю: настоящие
    доли пикселя (2304.4) остаются лишним столбцом.
    """
    return math.ceil(px - max(1e-9, abs(px) * 1e-6))


def summary(desk: Desk, crop: CropView, img_w: int, img_h: int) -> Summary:
    plan = panel_plan(desk, crop, img_w, img_h)
    rect = Rect(crop.x_px, crop.y_px, desk.width_mm / crop.mm_per_px,
                desk.height_mm / crop.mm_per_px)
    shown = Rect(max(rect.x, 0.0), max(rect.y, 0.0),
                 min(rect.x + rect.w, float(img_w)) - max(rect.x, 0.0),
                 min(rect.y + rect.h, float(img_h)) - max(rect.y, 0.0))
    shown_area = max(0.0, shown.w) * max(0.0, shown.h)
    desk_area, photo_area = rect.w * rect.h, float(img_w * img_h)
    sides: dict[str, float] = {}
    for p in plan:
        for side, mm in p.missing:
            sides[side] = max(sides.get(side, 0.0), mm)
    return Summary(
        plan=tuple(plan), desk_rect=rect, upscale=upscale(desk, crop),
        mm_per_px=crop.mm_per_px,
        outside_share=(desk_area - shown_area) / desk_area if desk_area else 0.0,
        cut_share=(photo_area - shown_area) / photo_area if photo_area else 0.0,
        sides=tuple((side, sides[side]) for side in SIDES if side in sides),
        stamp=(_px_count(desk.width_mm / crop.mm_per_px),
               _px_count(desk.height_mm / crop.mm_per_px)),
    )


def rc_of(sum_: Summary, allow_upscale: float = MAX_UPSCALE) -> int:
    """Единственный судья `rcOf` (971): стол не накрыт либо источник мал."""
    return 8 if (any(not p.covered for p in sum_.plan)
                 or sum_.upscale > allow_upscale + 1e-4) else 0


def outside_percent(sum_: Summary) -> float:
    """Проценты «вне кадра»: площади сравниваются в float и дают −1.6e-16."""
    return max(0.0, sum_.outside_share * 100.0)


def _sides_text(sides: tuple[tuple[str, float], ...], dp: int, sep: str) -> str:
    return sep.join(f"{side} {mm:.{dp}f} мм" for side, mm in sides)


def refusal_reason(sum_: Summary, allow_upscale: float = MAX_UPSCALE) -> str:
    """Почему `wallfit fit` откажет — одна формулировка на строку состояния и таблицу.

    Двери те же, что у `rc_of`: сначала некрытые панели, потом потолок апскейла.
    Флаг в скобках — только для строки состояния; ячейка таблицы короче на полстроки.
    """
    uncovered = [p for p in sum_.plan if not p.covered]
    if uncovered:
        return f"стол вне кадра: {_sides_text(sum_.sides, 1, ', ')}"
    if sum_.upscale > allow_upscale + 1e-4:
        return (f"апскейл {sum_.upscale:.2f}× > {allow_upscale:.2f}× (--allow-upscale)")
    return "стол накрыт"


def status_text(sum_: Summary, allow_upscale: float = MAX_UPSCALE) -> str:
    """`statusText` (987): код возврата, факт про файл, причина и два числа."""
    rc = rc_of(sum_, allow_upscale)
    return (f"rc {rc} · " + ("файла на диске нет" if rc else "файл пишется") +
            f" · {refusal_reason(sum_, allow_upscale)} · "
            f"вне кадра {outside_percent(sum_):.1f} % · "
            f"{sum_.mm_per_px:.6f} мм/px")


def desk_size_text(desk: Desk) -> str:
    """`#dsize` (1010): габарит стола и холст, если он известен."""
    text = f"стол {desk.width_mm:g}×{desk.height_mm:g} мм"
    if desk.canvas_w and desk.canvas_h:
        text += f" · холст {desk.canvas_w}×{desk.canvas_h}"
    return text


def cover_label(p: PanelPlan, joiner: str, dp: int) -> str:
    """`coverLabel` (525): то же слово, что поле `covered` в `fit --json`."""
    if p.covered:
        return COVERED
    if not p.missing:
        return OUTSIDE
    return "вне кадра" + joiner + ", ".join(
        f"{side} {mm:.{dp}f}" for side, mm in p.missing)


def read_rows(sum_: Summary, img_w: int, img_h: int, name: str,
              allow_upscale: float = MAX_UPSCALE) -> list[tuple[str, str, str]]:
    """Таблица «что видно» (1052): семь строк — ярлык, значение, класс good/bad."""
    over = sum_.upscale > allow_upscale + 1e-4
    uncovered = [p for p in sum_.plan if not p.covered]
    rc = rc_of(sum_, allow_upscale)
    # Правка по рецензии 29.11 (§3.2): у отказа две двери, и «вердикт» обязан
    # называть ту, которая сработала. Прежняя строка краснела только из-за
    # некрытых панелей, и при «стол накрыт, но источник мал» вся таблица, кроме
    # апскейла, оставалась зелёной рядом с красной строкой состояния.
    why = (", ".join(p.name for p in uncovered)
           or refusal_reason(sum_, allow_upscale).split(" (")[0])
    pct = outside_percent(sum_)
    return [
        ("апскейл", f"{sum_.upscale:.3f}" + (" · rc 8" if over else ""),
         "bad" if over else ""),
        ("источник", f"{sum_.stamp[0]}x{sum_.stamp[1]} px", ""),
        ("вне кадра", f"{pct:.1f} % стола", "bad" if pct >= 0.05 else "good"),
        ("обрезать", f"{sum_.cut_share * 100.0:.1f} % кадра", ""),
        ("пропуск", _sides_text(sum_.sides, 0, " · ") if sum_.sides else "нет", ""),
        ("вердикт", GOOD_VERDICT if not rc else f"rc 8 — {why}",
         "good" if not rc else "bad"),
        ("кадр", f"{img_w}x{img_h} px · {name}", ""),
    ]


def uncovered(desk: Desk, crop: CropView, img_w: int, img_h: int,
              tol_px: float = COVER_TOL_PX) -> list[str]:
    """Имена панелей, окно источника которых не влезает в кадр.

    Это `p.covered` в `fit --json`, `missing()` макета и та же дверь, что в
    `fit::desk_fit`: сравнение идёт в миллиметрах стола с допуском в полпикселя,
    потому что окно источника считается непрерывно, а вырезается — по пикселям.
    """
    return [p.name for p in panel_plan(desk, crop, img_w, img_h, tol_px) if not p.covered]


def refuses(desk: Desk, crop: CropView, img_w: int, img_h: int,
            allow_upscale: float = MAX_UPSCALE) -> bool:
    """Те же две двери, что у `rcOf` в макете: стол не накрыт либо источник мал.

    Третьей двери («дорисуем полосу») в продукте с 15.11 нет, поэтому превью и
    стадия красны ровно там, где `wallfit fit` откажет.
    """
    return bool(uncovered(desk, crop, img_w, img_h)) or upscale(desk, crop) > allow_upscale + 1e-4


def thumb_rect(desk: Desk, crop: CropView, img_w: int, img_h: int,
               canvas_w: int = THUMB_W, canvas_h: int = THUMB_H) -> Rect:
    """Окно стола на превью кадра: тот же кадр, вписанный в маленький холст.

    Масштаб превью — `min`, а не `max`: показывается весь кадр целиком, иначе
    человек не увидел бы, что именно отсекается.
    """
    k = min(canvas_w / img_w, canvas_h / img_h)
    ox, oy = (canvas_w - img_w * k) / 2, (canvas_h - img_h * k) / 2
    return Rect(ox + crop.x_px * k, oy + crop.y_px * k,
                desk.width_mm / crop.mm_per_px * k, desk.height_mm / crop.mm_per_px * k)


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


def parse_num(text: object) -> float | None:
    """Число из поля: пробелы по краям и запятая вместо точки — не ошибка.

    Поле «масштаб» в макете — `<input type="number">` (271), а в русской локали
    браузер принимает «0,5»; GTK-`Entry` такой подсказки не даёт, и человек
    печатает то, что привык. Мусор остаётся None: окно обязано показать отказ,
    а не молча пересчитать кадр по другому правилу.
    """
    raw = str(text).strip().replace(",", ".")
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _pair(text: object) -> tuple[float, float] | None:
    """`"0.5,0.4"` → пара; битая форма — None, потому что поле печатает человек."""
    parts = str(text or "").replace(" ", "").split(",")
    if len(parts) != 2:
        return None
    a, b = parse_num(parts[0]), parse_num(parts[1])
    return None if a is None or b is None else (a, b)


FRAME_FIELDS = ("mm_per_px", "focus", "shift", "allow_upscale")


def field_ok(name: str, text: object) -> bool:
    """Разбирается ли поле `name` так, как его поймёт расчёт кадра.

    Пустое — всегда «да»: у каждого поля есть осмысленный дефолт (`edges_view`
    для масштаба, центр для фокуса, ноль для сдвига, потолок макета для
    апскейла). Доля вне `[0,1]` — «нет»: на ней CLI отдаёт rc 3, и показывать
    её принятой окно не вправе.
    """
    raw = str(text or "").strip()
    if not raw:
        return True
    if name in ("mm_per_px", "allow_upscale"):
        value = parse_num(raw)
        if value is None:
            return False
        return value >= 0 if name == "allow_upscale" else value > 0
    if name == "focus":
        pair = _pair(raw)
        return pair is not None and all(0.0 <= uv <= 1.0 for uv in pair)
    if name == "shift":
        return _pair(raw) is not None
    raise ValueError(f"неизвестное поле кадра: {name}")


def bad_frame_fields(**fields: object) -> tuple[str, ...]:
    """Имена полей секции «кадр», которые окно не смогло разобрать.

    Порядок — `FRAME_FIELDS`, он же порядок полей в секции: по этим ключам окно
    красит рамку и оставляет в расчёте прежнее значение.
    """
    return tuple(name for name in FRAME_FIELDS
                 if name in fields and not field_ok(name, fields[name]))


def crop_from_fields(desk: Desk, img_w: int, img_h: int, mm_per_px: str = "",
                     focus: str = "", shift: str = "") -> CropView:
    """Кадр из трёх полей секции «кадр» — тех же чисел, что печатает `to_fields`.

    Пустое поле масштаба = `edges_view` (правка владельца 28.11.2026, п. 8), а не
    cover: секция обязана печатать тот же рецепт, которым заполняет поле при
    выборе фото, иначе превью и `wallfit fit` разошлись бы на десятки миллиметров.

    Порядок — как в `desk_fit` (`src/fit.rs:241`): сначала якорь `u·(img − окно)`,
    поверх него сдвиг в миллиметрах стола. Пустой фокус = центр, это `--gravity
    center` по умолчанию; напечатанный же рецепт всегда несёт `--focus 0,0`, так что
    «пусто» и «0,0» дают разные окна — нарочно, иначе секция не воспроизвела бы
    то, что рисует стадия. Доля вне `[0,1]` — мусор: CLI на неё отдаёт rc 3.
    """
    mpp = parse_num(mm_per_px)
    if mpp is None or mpp <= 0:
        return edges_view(desk, img_w, img_h)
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
