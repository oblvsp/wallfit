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
# лог `/tmp/palettes.txt`): фон — самая частая корзина шага 8, акценты — две самые
# дальние от фона корзины с долей >= 0,5 % (у f10/f17 — 0,05 %). Порядок кортежа:
# фон, затем акценты по убыванию удалённости. title/note — `prompts.txt`,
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
    ),
    "f02": Scene(
        slug="f02",
        title="f02 moon-row-night",
        note="deep navy night sky with tiny scattered silver star dots and one "
             "small crescent moon in the upper third",
        palette=("#040C34", "#646C8C", "#5C648C"),
    ),
    "f03": Scene(
        slug="f03",
        title="f03 layered-dunes",
        note="first smooth sand dune layers in light muted amber and sand tones, "
             "clean flowing curves only, big open sky above",
        palette=("#FCF4DC", "#442C14", "#4C2C14"),
    ),
    "f04": Scene(
        slug="f04",
        title="f04 fog-pines",
        note="a few tiny pine tree silhouettes standing between clean horizontal "
             "fog bands, sparse and distant",
        palette=("#FCF4EC", "#2C3C3C", "#2C443C"),
    ),
    "f05": Scene(
        slug="f05",
        title="f05 topo-contours",
        note="thin elegant topographic contour lines entering from the left edge, "
             "partially open, on warm cream background",
        palette=("#FCF4E4", "#FCFCEC", "#FCF4EC"),
    ),
    "f06": Scene(
        slug="f06",
        title="f06 paper-layers",
        note="two large translucent rounded paper layers entering diagonally from "
             "the left edge with clean shadows between",
        palette=("#FCF4EC", "#F4BCB4", "#B4DCF4"),
    ),
    # таблица §4 спеки, фон и набор акцентов воспроизведены замером 12.12
    "f07": Scene(
        slug="f07",
        title="f07 duotone-circle",
        note="clean dusty blue field with a cream zone entering from the right "
             "edge, bauhaus poster style, flat colors only",
        palette=("#FCECD4", "#042C64", "#042C6C"),
    ),
    "f08": Scene(
        slug="f08",
        title="f08 mountain-ink-line",
        note="a single continuous thin charcoal ink line entering from the left "
             "and rising gently, sumi-e style on warm ivory paper background",
        palette=("#FCF4EC", "#DCD4CC", "#E4DCD4"),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f09": Scene(
        slug="f09",
        title="f09 calm-sea-sail",
        note="flat horizontal sea bands in graded dusty blues with an empty "
             "horizon, calm and minimal",
        palette=("#F4F4F4", "#2C546C", "#34546C"),
    ),
    "f10": Scene(
        slug="f10",
        title="f10 dot-grid",
        note="a sparse regular grid of small graphite grey dots on warm off-white "
             "background with one or two dots accented in muted orange, precise "
             "and rhythmic",
        palette=("#FCF4EC", "#545454", "#5C5C54"),
    ),
    "f11": Scene(
        slug="f11",
        title="f11 desert-crescent",
        note="one smooth dark dune curve rising from the left edge under a deep "
             "charcoal blue night sky, minimal and quiet",
        palette=("#241C1C", "#545C6C", "#4C5C6C"),
    ),
    "f12": Scene(
        slug="f12",
        title="f12 wheat-stalks",
        note="a few minimal wheat stalk silhouettes leaning softly to the right, "
             "entering from the left edge",
        palette=("#FCF4DC", "#ECBC5C", "#ECBC64"),
    ),
    "f13": Scene(
        slug="f13",
        title="f13 sun-arch-stripes",
        note="clean cream sky with a flat muted brick red horizon band entering "
             "from the right edge, poster style flat colors",
        palette=("#FCF4E4", "#B44434", "#AC443C"),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f14": Scene(
        slug="f14",
        title="f14 lowpoly-crystal",
        note="a plain muted teal field with two small low-poly rocks entering "
             "from the bottom edge, clean flat shading",
        palette=("#347474", "#D4E4D4", "#CCDCD4"),
    ),
    "f15": Scene(
        slug="f15",
        title="f15 rain-streaks",
        note="a few thin diagonal rain streaks over a cool grey gradient field, "
             "sparse and quiet",
        palette=("#E4E4E4", "#44546C", "#4C5C74"),
    ),
    "f16": Scene(
        slug="f16",
        title="f16 sky-balloon",
        note="vast clean sky gradient in muted dusty lilac and peach with one "
             "single small flat cloud",
        palette=("#C4DCEC", "#8C849C", "#94849C"),
    ),
    "f17": Scene(
        slug="f17",
        title="f17 indigo-wave-line",
        note="a single clean indigo line entering low from the left edge beginning "
             "to rise, on pale warm paper background, ukiyo-e inspired but very "
             "sparse",
        palette=("#FCF4EC", "#2C3494", "#FCFCFC"),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f18": Scene(
        slug="f18",
        title="f18 stone-cairns",
        note="still mirror water with distant hazy mountain layers entering from "
             "the left, no stones, calm dawn light",
        palette=("#FCF4E4", "#2C3C4C", "#3C4C54"),
    ),
    "f19": Scene(
        slug="f19",
        title="f19 aurora-fields",
        note="crisp clean aurora bands entering from the upper left over a flat "
             "dark snow field",
        palette=("#040414", "#E4FCDC", "#346C4C"),
    ),
    "f20": Scene(
        slug="f20",
        title="f20 blossom-branch",
        note="a few flat five-petal dusty pink cherry blossoms drifting free on a "
             "clean ivory background, airy and sparse",
        palette=("#FCF4EC", "#DCACAC", "#ECACAC"),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f21": Scene(
        slug="f21",
        title="f21 skyline-dusk",
        note="a flat minimal city skyline silhouette entering low from the left "
             "edge under a clean dusk gradient sky",
        palette=("#3C343C", "#FCF4E4", "#FC8424"),
    ),
    "f22": Scene(
        slug="f22",
        title="f22 zen-enso",
        note="subtly raked sand texture with gentle parallel grooves, no circle, "
             "warm beige tones",
        palette=("#FCF4E4", "#E4C49C", "#F4ECDC"),
    ),
    "f23": Scene(
        slug="f23",
        title="f23 drifting-feathers",
        note="one small delicate feather entering from the upper left in a clean "
             "vertical gradient, airy",
        palette=("#FCF4E4", "#849CB4", "#8CA4BC"),
    ),
    "f24": Scene(
        slug="f24",
        title="f24 lighthouse-beam",
        note="dark calm night sea with the clean edge of a light cone entering "
             "from the right, no lighthouse",
        palette=("#042C5C", "#FCECC4", "#FCECBC"),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f25": Scene(
        slug="f25",
        title="f25 iceberg-mirror",
        note="mirror-still pale aqua water with a crisp reflection of distant ice "
             "entering from the right, no icebergs yet",
        palette=("#CCECF4", "#7CB4CC", "#84BCD4"),
    ),
    "f26": Scene(
        slug="f26",
        title="f26 desert-arch",
        note="smooth desert floor with low dunes entering from the left under a "
             "flat dusk sky, no arch yet",
        palette=("#CC7C5C", "#FCDCAC", "#FCD4AC"),
    ),
    "f27": Scene(
        slug="f27",
        title="f27 koi-ripples",
        note="dark calm ink-green water with thin concentric ripple rings entering "
             "from the right, no fish",
        palette=("#14241C", "#144C3C", "#144C34"),
    ),
    "f28": Scene(
        slug="f28",
        title="f28 mist-forest-layers",
        note="the nearest deep pine forest silhouette band entering from the left "
             "with clean mist bands between layers",
        palette=("#ECECE4", "#040C14", "#040C1C"),
    ),
    # замер 12.12, вне таблицы §4 спеки
    "f29": Scene(
        slug="f29",
        title="f29 salt-mirror-dawn",
        note="mirror-flat salt landscape reflecting a clean pink dawn sky, pure "
             "reflection gradient, no objects",
        palette=("#FCDC9C", "#8484C4", "#848CC4"),
    ),
    "f30": Scene(
        slug="f30",
        title="f30 orbit-rings",
        note="thin concentric orbit ring arcs entering from the right edge on a "
             "deep navy background, one tiny satellite dot",
        palette=("#040C24", "#041C3C", "#04143C"),
    ),
}

_HEX = re.compile(r"#[0-9A-F]{6}")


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


_validate()
