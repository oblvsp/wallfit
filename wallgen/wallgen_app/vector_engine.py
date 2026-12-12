"""Реестр 30 векторных сюжетов (спека §4): слаг, фраза, палитра, набор примитивов.

Сюжеты и палитры — дословно из готовой библиотеки обоев; hex для 14 сюжетов снят
прогоном 12.12 (спека §4), для остальных 16 — тем же замером по их кадрам.
"""
from __future__ import annotations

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


# Палитры — прогон 12.12 (`~/.cache/wallgen-evidence/svg-probe/best_contrast.py`,
# лог `~/.cache/wallgen-evidence/svg-probe/palettes.log`): фон — самая частая корзина шага 8,
# акценты — две самые дальние от фона корзины с долей >= 0,5 % (у f10/f17 — 0,05 %).
# Порядок кортежа: фон, затем акценты по убыванию удалённости. title/note — `prompts.txt`,
# раздел `== gigachat minimal ==` (Ruling 8): заголовок `fNN name` и первая
# описательная строка base-промпта левой панели.
SCENES: dict[str, Scene] = {
    # замер 12.12, вне таблицы §4 спеки
    "f01": Scene(
        slug="f01",
        title="f01 sun-disc-dawn",
        note="vast smooth dawn sky in muted peach and dusty rose with one thin "
             "horizon line entering from the right edge, distant low mountains "
             "silhouette on that line",
        palette=("#BCA48C", "#FCE4BC", "#FCDCBC"),
        ops=(("bg",), ("band", 0.55, 1.0, 2), ("hline", 0.55, 4, 2),
             ("disc", 0.50, 0.38, 0.18, 1),
             ("poly", [(0.0, 0.55), (0.18, 0.47), (0.30, 0.55)], 2)),
    ),
    "f02": Scene(
        slug="f02",
        title="f02 moon-row-night",
        note="deep navy night sky with tiny scattered silver star dots and one "
             "small crescent moon in the upper third",
        palette=("#040C34", "#646C8C", "#5C648C"),
        ops=(("bg",),
             ("disc", 0.22, 0.22, 0.045, 1), ("disc", 0.50, 0.32, 0.055, 2),
             ("disc", 0.78, 0.18, 0.040, 1),
             ("dots", 128, 0.004, 1, 40, 2)),
    ),
    "f03": Scene(
        slug="f03",
        title="f03 layered-dunes",
        note="first smooth sand dune layers in light muted amber and sand tones, "
             "clean flowing curves only, big open sky above",
        palette=("#FCF4DC", "#442C14", "#4C2C14"),
        ops=(("bg",),
             ("poly", [(0.0, 0.52), (0.25, 0.44), (0.50, 0.52), (0.75, 0.46),
                       (1.0, 0.54), (1.0, 1.0), (0.0, 1.0)], 2),
             ("poly", [(0.0, 0.64), (0.30, 0.56), (0.55, 0.64), (0.80, 0.58),
                       (1.0, 0.66), (1.0, 1.0), (0.0, 1.0)], 1),
             ("poly", [(0.0, 0.78), (0.28, 0.70), (0.58, 0.78), (0.85, 0.72),
                       (1.0, 0.80), (1.0, 1.0), (0.0, 1.0)], 2)),
    ),
    "f04": Scene(
        slug="f04",
        title="f04 fog-pines",
        note="a few tiny pine tree silhouettes standing between clean horizontal "
             "fog bands, sparse and distant",
        palette=("#FCF4EC", "#2C3C3C", "#2C443C"),
        ops=(("bg",),
             ("band", 0.30, 0.34, 1),
             ("poly", [(0.05, 0.50), (0.09, 0.42), (0.13, 0.50), (0.17, 0.44),
                       (0.21, 0.50), (0.25, 0.41), (0.29, 0.50), (0.33, 0.45),
                       (0.37, 0.50)], 2),
             ("band", 0.62, 0.66, 1),
             ("poly", [(0.55, 0.82), (0.60, 0.73), (0.65, 0.82), (0.70, 0.75),
                       (0.75, 0.82), (0.80, 0.72), (0.85, 0.82)], 2)),
    ),
    "f05": Scene(
        slug="f05",
        title="f05 topo-contours",
        note="thin elegant topographic contour lines entering from the left edge, "
             "partially open, on warm cream background",
        palette=("#FCF4E4", "#FCFCEC", "#FCF4EC"),
        ops=(("bg",),
             ("ring", 0.42, 0.50, 0.10, 3, 1), ("ring", 0.42, 0.50, 0.18, 3, 2),
             ("ring", 0.42, 0.50, 0.26, 3, 1), ("ring", 0.42, 0.50, 0.34, 3, 2)),
    ),
    "f06": Scene(
        slug="f06",
        title="f06 paper-layers",
        note="two large translucent rounded paper layers entering diagonally from "
             "the left edge with clean shadows between",
        palette=("#FCF4EC", "#F4BCB4", "#B4DCF4"),
        ops=(("bg",),
             ("poly", [(0.05, 0.15), (0.55, 0.05), (0.75, 0.45), (0.25, 0.60)], 1),
             ("poly", [(0.30, 0.35), (0.80, 0.25), (0.95, 0.70), (0.45, 0.85)], 2),
             ("poly", [(0.60, 0.55), (0.90, 0.50), (0.98, 0.80), (0.68, 0.88)], 1)),
    ),
    # таблица §4 спеки, фон и набор акцентов воспроизведены замером 12.12
    "f07": Scene(
        slug="f07",
        title="f07 duotone-circle",
        note="clean dusty blue field with a cream zone entering from the right "
             "edge, bauhaus poster style, flat colors only",
        palette=("#FCECD4", "#042C64", "#042C6C"),
        ops=(("bg",),
             ("poly", [(0.0, 0.0), (0.30, 0.0), (0.30, 1.0), (0.0, 1.0)], 1),
             ("poly", [(0.70, 0.0), (1.0, 0.0), (1.0, 1.0), (0.70, 1.0)], 2),
             ("disc", 0.48, 0.45, 0.28, 1)),
    ),
    "f08": Scene(
        slug="f08",
        title="f08 mountain-ink-line",
        note="a single continuous thin charcoal ink line entering from the left "
             "and rising gently, sumi-e style on warm ivory paper background",
        palette=("#FCF4EC", "#DCD4CC", "#E4DCD4"),
        ops=(("bg",),
             ("line", [(0.05, 0.72), (0.22, 0.50), (0.34, 0.60), (0.50, 0.38),
                       (0.64, 0.54), (0.78, 0.44), (0.95, 0.52)], 4, 1),
             ("line", [(0.10, 0.80), (0.30, 0.68), (0.52, 0.74), (0.74, 0.64),
                       (0.95, 0.70)], 3, 2),
             ("disc", 0.52, 0.20, 0.025, 1)),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f09": Scene(
        slug="f09",
        title="f09 calm-sea-sail",
        note="flat horizontal sea bands in graded dusty blues with an empty "
             "horizon, calm and minimal",
        palette=("#F4F4F4", "#2C546C", "#34546C"),
        ops=(("bg",),
             ("band", 0.50, 0.66, 2), ("band", 0.66, 0.82, 1), ("band", 0.82, 1.00, 2),
             ("disc", 0.50, 0.515, 0.008, 0)),
    ),
    "f10": Scene(
        slug="f10",
        title="f10 dot-grid",
        note="a sparse regular grid of small graphite grey dots on warm off-white "
             "background with one or two dots accented in muted orange, precise "
             "and rhythmic",
        palette=("#FCF4EC", "#545454", "#5C5C54"),
        ops=(("bg",), ("dots", 128, 0.006, 1, 3, 2)),
    ),
    "f11": Scene(
        slug="f11",
        title="f11 desert-crescent",
        note="one smooth dark dune curve rising from the left edge under a deep "
             "charcoal blue night sky, minimal and quiet",
        palette=("#241C1C", "#545C6C", "#4C5C6C"),
        ops=(("bg",),
             ("poly", [(0.0, 0.72), (0.25, 0.60), (0.55, 0.68), (0.80, 0.62),
                       (1.0, 0.70), (1.0, 1.0), (0.0, 1.0)], 1),
             ("disc", 0.50, 0.24, 0.035, 2),
             ("disc", 0.18, 0.16, 0.006, 1), ("disc", 0.76, 0.12, 0.005, 1)),
    ),
    "f12": Scene(
        slug="f12",
        title="f12 wheat-stalks",
        note="a few minimal wheat stalk silhouettes leaning softly to the right, "
             "entering from the left edge",
        palette=("#FCF4DC", "#ECBC5C", "#ECBC64"),
        ops=(("bg",),
             ("line", [(0.08, 0.92), (0.11, 0.68), (0.16, 0.46)], 5, 1),
             ("line", [(0.15, 0.94), (0.19, 0.70), (0.25, 0.50)], 5, 2),
             ("line", [(0.22, 0.92), (0.27, 0.72), (0.34, 0.54)], 4, 1),
             ("line", [(0.03, 0.95), (0.05, 0.74), (0.09, 0.58)], 4, 2)),
    ),
    "f13": Scene(
        slug="f13",
        title="f13 sun-arch-stripes",
        note="clean cream sky with a flat muted brick red horizon band entering "
             "from the right edge, poster style flat colors",
        palette=("#FCF4E4", "#B44434", "#AC443C"),
        ops=(("bg",),
             ("band", 0.34, 0.40, 2), ("band", 0.46, 0.52, 1), ("band", 0.58, 0.64, 2),
             ("band", 0.70, 1.00, 1)),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f14": Scene(
        slug="f14",
        title="f14 lowpoly-crystal",
        note="a plain muted teal field with two small low-poly rocks entering "
             "from the bottom edge, clean flat shading",
        palette=("#347474", "#D4E4D4", "#CCDCD4"),
        ops=(("bg",),
             ("poly", [(0.16, 1.0), (0.26, 0.84), (0.36, 1.0)], 1),
             ("poly", [(0.30, 1.0), (0.42, 0.78), (0.52, 1.0)], 2),
             ("poly", [(0.56, 1.0), (0.63, 0.72), (0.70, 0.88), (0.78, 0.70),
                       (0.86, 1.0)], 1)),
    ),
    "f15": Scene(
        slug="f15",
        title="f15 rain-streaks",
        note="a few thin diagonal rain streaks over a cool grey gradient field, "
             "sparse and quiet",
        palette=("#E4E4E4", "#44546C", "#4C5C74"),
        ops=(("bg",),
             ("line", [(0.14, 0.10), (0.20, 0.56)], 3, 1),
             ("line", [(0.34, 0.06), (0.42, 0.62)], 3, 2),
             ("line", [(0.56, 0.14), (0.63, 0.70)], 3, 1),
             ("line", [(0.78, 0.08), (0.86, 0.64)], 3, 2)),
    ),
    "f16": Scene(
        slug="f16",
        title="f16 sky-balloon",
        note="vast clean sky gradient in muted dusty lilac and peach with one "
             "single small flat cloud",
        palette=("#C4DCEC", "#8C849C", "#94849C"),
        ops=(("bg",),
             ("poly", [(0.62, 0.30), (0.74, 0.27), (0.82, 0.32), (0.70, 0.35)], 2),
             ("disc", 0.44, 0.36, 0.055, 1),
             ("poly", [(0.42, 0.46), (0.46, 0.46), (0.45, 0.50), (0.43, 0.50)], 2)),
    ),
    "f17": Scene(
        slug="f17",
        title="f17 indigo-wave-line",
        note="a single clean indigo line entering low from the left edge beginning "
             "to rise, on pale warm paper background, ukiyo-e inspired but very "
             "sparse",
        palette=("#FCF4EC", "#2C3494", "#FCFCFC"),
        ops=(("bg",),
             ("line", [(0.05, 0.70), (0.24, 0.66), (0.44, 0.56), (0.56, 0.40),
                       (0.63, 0.30), (0.67, 0.40), (0.74, 0.56), (0.95, 0.62)], 6, 1),
             ("disc", 0.655, 0.315, 0.022, 2),
             ("disc", 0.585, 0.275, 0.008, 2)),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f18": Scene(
        slug="f18",
        title="f18 stone-cairns",
        note="still mirror water with distant hazy mountain layers entering from "
             "the left, no stones, calm dawn light",
        palette=("#FCF4E4", "#2C3C4C", "#3C4C54"),
        ops=(("bg",),
             ("poly", [(0.0, 0.42), (0.22, 0.34), (0.48, 0.42), (0.72, 0.36),
                       (1.0, 0.42), (1.0, 0.48), (0.0, 0.48)], 2),
             ("poly", [(0.0, 0.48), (0.18, 0.42), (0.44, 0.48), (0.68, 0.43),
                       (1.0, 0.48), (1.0, 0.54), (0.0, 0.54)], 1),
             ("poly", [(0.0, 0.54), (0.22, 0.60), (0.48, 0.54), (0.72, 0.59),
                       (1.0, 0.54), (1.0, 0.56), (0.0, 0.56)], 2)),
    ),
    "f19": Scene(
        slug="f19",
        title="f19 aurora-fields",
        note="crisp clean aurora bands entering from the upper left over a flat "
             "dark snow field",
        palette=("#040414", "#E4FCDC", "#346C4C"),
        ops=(("bg",),
             ("poly", [(0.0, 0.06), (0.30, 0.0), (0.52, 0.22), (0.18, 0.28)], 2),
             ("poly", [(0.12, 0.18), (0.44, 0.10), (0.68, 0.34), (0.34, 0.42)], 1),
             ("poly", [(0.30, 0.30), (0.58, 0.22), (0.86, 0.44), (0.56, 0.52)], 2)),
    ),
    "f20": Scene(
        slug="f20",
        title="f20 blossom-branch",
        note="a few flat five-petal dusty pink cherry blossoms drifting free on a "
             "clean ivory background, airy and sparse",
        palette=("#FCF4EC", "#DCACAC", "#ECACAC"),
        ops=(("bg",),
             ("line", [(0.0, 0.56), (0.24, 0.50), (0.48, 0.54), (0.72, 0.48),
                       (0.92, 0.52)], 4, 1),
             ("disc", 0.28, 0.44, 0.030, 2), ("disc", 0.52, 0.50, 0.026, 1),
             ("disc", 0.76, 0.44, 0.022, 2)),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f21": Scene(
        slug="f21",
        title="f21 skyline-dusk",
        note="a flat minimal city skyline silhouette entering low from the left "
             "edge under a clean dusk gradient sky",
        palette=("#3C343C", "#FCF4E4", "#FC8424"),
        ops=(("bg",),
             ("band", 0.00, 0.70, 1),
             ("poly", [(0.0, 0.70), (0.07, 0.70), (0.07, 0.60), (0.13, 0.60),
                       (0.13, 0.66), (0.21, 0.66), (0.21, 0.52), (0.27, 0.52),
                       (0.27, 0.64), (0.35, 0.64), (0.35, 0.58), (0.43, 0.58),
                       (0.43, 0.68), (0.51, 0.68), (0.51, 0.61), (0.59, 0.61),
                       (0.59, 0.70), (0.67, 0.70), (0.67, 0.56), (0.73, 0.56),
                       (0.73, 0.66), (0.81, 0.66), (0.81, 0.60), (0.89, 0.60),
                       (0.89, 0.70), (1.0, 0.70), (1.0, 1.0), (0.0, 1.0)], 0),
             ("hline", 0.70, 6, 2)),
    ),
    "f22": Scene(
        slug="f22",
        title="f22 zen-enso",
        note="subtly raked sand texture with gentle parallel grooves, no circle, "
             "warm beige tones",
        palette=("#FCF4E4", "#E4C49C", "#F4ECDC"),
        ops=(("bg",),
             ("hline", 0.20, 3, 1), ("hline", 0.38, 3, 1), ("hline", 0.56, 3, 1),
             ("ring", 0.50, 0.50, 0.22, 8, 1)),
    ),
    "f23": Scene(
        slug="f23",
        title="f23 drifting-feathers",
        note="one small delicate feather entering from the upper left in a clean "
             "vertical gradient, airy",
        palette=("#FCF4E4", "#849CB4", "#8CA4BC"),
        ops=(("bg",),
             ("line", [(0.12, 0.16), (0.17, 0.26), (0.21, 0.36), (0.23, 0.46)], 3, 1),
             ("line", [(0.45, 0.30), (0.51, 0.39), (0.55, 0.48), (0.57, 0.58)], 3, 2),
             ("line", [(0.73, 0.46), (0.79, 0.55), (0.83, 0.64), (0.85, 0.74)], 2, 1)),
    ),
    "f24": Scene(
        slug="f24",
        title="f24 lighthouse-beam",
        note="dark calm night sea with the clean edge of a light cone entering "
             "from the right, no lighthouse",
        palette=("#042C5C", "#FCECC4", "#FCECBC"),
        ops=(("bg",),
             ("poly", [(0.78, 0.24), (1.0, 0.38), (1.0, 0.66), (0.78, 0.54)], 1),
             ("disc", 0.78, 0.39, 0.012, 1),
             ("hline", 0.66, 4, 2)),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f25": Scene(
        slug="f25",
        title="f25 iceberg-mirror",
        note="mirror-still pale aqua water with a crisp reflection of distant ice "
             "entering from the right, no icebergs yet",
        palette=("#CCECF4", "#7CB4CC", "#84BCD4"),
        ops=(("bg",),
             ("poly", [(0.66, 0.50), (0.74, 0.36), (0.82, 0.50)], 2),
             ("poly", [(0.78, 0.50), (0.88, 0.30), (0.98, 0.50)], 1),
             ("poly", [(0.66, 0.50), (0.74, 0.62), (0.82, 0.50)], 2),
             ("poly", [(0.78, 0.50), (0.88, 0.68), (0.98, 0.50)], 1)),
    ),
    "f26": Scene(
        slug="f26",
        title="f26 desert-arch",
        note="smooth desert floor with low dunes entering from the left under a "
             "flat dusk sky, no arch yet",
        palette=("#CC7C5C", "#FCDCAC", "#FCD4AC"),
        ops=(("bg",),
             ("band", 0.00, 0.58, 2),
             ("poly", [(0.0, 0.66), (0.22, 0.58), (0.50, 0.64), (0.78, 0.59),
                       (1.0, 0.65), (1.0, 1.0), (0.0, 1.0)], 1),
             ("disc", 0.62, 0.44, 0.045, 0)),
    ),
    "f27": Scene(
        slug="f27",
        title="f27 koi-ripples",
        note="dark calm ink-green water with thin concentric ripple rings entering "
             "from the right, no fish",
        palette=("#14241C", "#144C3C", "#144C34"),
        ops=(("bg",),
             ("ring", 0.62, 0.50, 0.10, 3, 1), ("ring", 0.62, 0.50, 0.20, 3, 2),
             ("disc", 0.40, 0.46, 0.018, 2), ("disc", 0.46, 0.56, 0.016, 1)),
    ),
    "f28": Scene(
        slug="f28",
        title="f28 mist-forest-layers",
        note="the nearest deep pine forest silhouette band entering from the left "
             "with clean mist bands between layers",
        palette=("#ECECE4", "#040C14", "#040C1C"),
        ops=(("bg",),
             ("poly", [(0.0, 0.40), (0.25, 0.34), (0.55, 0.40), (0.80, 0.35),
                       (1.0, 0.41), (1.0, 0.46), (0.0, 0.46)], 2),
             ("poly", [(0.0, 0.55), (0.30, 0.48), (0.60, 0.55), (0.85, 0.50),
                       (1.0, 0.56), (1.0, 0.62), (0.0, 0.62)], 1),
             ("poly", [(0.0, 0.74), (0.28, 0.66), (0.58, 0.74), (0.84, 0.68),
                       (1.0, 0.75), (1.0, 0.84), (0.0, 0.84)], 1)),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f29": Scene(
        slug="f29",
        title="f29 salt-mirror-dawn",
        note="mirror-flat salt landscape reflecting a clean pink dawn sky, pure "
             "reflection gradient, no objects",
        palette=("#FCDC9C", "#8484C4", "#848CC4"),
        ops=(("bg",),
             ("band", 0.00, 0.50, 1), ("band", 0.50, 1.00, 2),
             ("hline", 0.50, 4, 0)),
    ),
    "f30": Scene(
        slug="f30",
        title="f30 orbit-rings",
        note="thin concentric orbit ring arcs entering from the right edge on a "
             "deep navy background, one tiny satellite dot",
        palette=("#040C24", "#041C3C", "#04143C"),
        ops=(("bg",),
             ("ring", 0.50, 0.50, 0.12, 2, 1), ("ring", 0.50, 0.50, 0.22, 2, 1),
             ("ring", 0.50, 0.50, 0.34, 2, 1),
             ("disc", 0.50, 0.50, 0.02, 1)),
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


def build_svg(slug: str, desk) -> str:
    """SVG-источник истины: один холст 4024×1920, палитра сюжета, примитивы пресета.

    Фолбэка нет: неизвестный слаг и стол не из трёх панелей — отказ вслух (спека §5).
    """
    scene = SCENES.get(slug)
    if scene is None:
        raise SceneError(f"сюжет {slug!r} не найден в реестре из 30 (доступны f01…f30)")
    _check(desk)
    body = "".join(_emit(op, scene.palette) for op in scene.ops)
    count = body.count("<")
    if count < 4:
        raise SceneError(f"сюжет {slug!r} не содержит примитивов — пустой кадр не рисуем")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{CANVAS_W}" height="{CANVAS_H}" '
            f'viewBox="0 0 {CANVAS_W} {CANVAS_H}" data-wallgen-style="{slug}" '
            f'data-primitives="{count}">{body}</svg>')


def primitive_count(svg_text: str) -> int:
    head = svg_text.split(">", 1)[0]
    return int(head.split('data-primitives="')[1].split('"')[0])
