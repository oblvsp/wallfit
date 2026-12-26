"""Нарезка любого фото под измеренный стол: поля секции «кадр», имя результата, вызов движка.

Ответственность одна — превратить заполненные поля в аргументы `wallfit fit` и решить,
как назовётся файл. Значения не перепроверяем: вторая валидация в python была бы вторым
мнением о том же флаге, а отказ движок формулирует точнее.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import wallfit
from .settings import Config

MAX_STEM = 40
FALLBACK_STEM = "срез"
# наш суффикс «-8 хеш-символов»; чужое имя вида «постер-ночь» регулярка не трогает
_CUT_SUFFIX = re.compile(r"-[0-9a-f]{8}$")
_JUNK = re.compile(r"[^0-9A-Za-z_\u0400-\u04FF-]+")


@dataclass(frozen=True)
class Field:
    key: str                          # имя опции для wallfit.fit
    flag: str                         # как тот же флаг выглядит в argv
    label: str                        # метка поля
    help: str                         # что принимает и зачем
    kind: str = "text"                # "text" | "file" | "choice"
    choices: tuple[str, ...] = ()
    hint: str = ""                    # образец формата в пустом поле
    default: str = ""                 # что отправляем, когда поле пусто


# Правки владельца 28.11 (вечер): поля `лист предпросмотра` и `масштаб листа`
# удалены (п. 5), а `раскладка` ушла из рельса в меню «⋮» (п. 6) — её значение
# окно несёт отдельно от секции, поэтому в FIELDS её нет, но `options()` по-
# прежнему передаёт движку. Полоса по умолчанию выключена (п. 4): пустое поле
# означает `--band-mm 0`, а не движковский 40 мм.
FIELDS: tuple[Field, ...] = (
    Field("config", "--config", "config.json апстрима",
          "чужой конфиг как источник рамок; обычно не нужен", "file"),
    Field("bezels", "--bezels", "рамки",
          "NAME=MM через запятую, поверх конфига; пусто — из конфига",
          hint="DP-2=5,DP-5=20"),
    Field("gravity", "--gravity", "якорь",
          "куда ставить окно в кадре; с фокусом несовместимо", "choice",
          ("", "center", "top", "golden")),
    Field("focus", "--focus", "фокус",
          "доли 0..1 по осям, «u,v»; несовместимо с якорем", hint="0.5,0.4"),
    Field("shift", "--shift", "сдвиг",
          "миллиметры стола после якоря, «dx,dy»; отрицательные можно", hint="-60,0"),
    Field("mm_per_px", "--mm-per-px", "масштаб",
          "явный мм/px вместо cover-правила по кадру", hint="0.26"),
    Field("allow_upscale", "--allow-upscale", "потолок растяжения",
          "во сколько раз допустимо увеличивать источник (у движка 2)", hint="1"),
    Field("band_mm", "--band-mm", "полоса, мм",
          "ширина полосы под верхнюю панель; 0 — без полосы (у движка 40)",
          hint="40", default="0"),
    Field("band_color", "--band-color", "цвет полосы",
          "#rrggbb; пусто — посчитать по кадру", hint="#101418"),
    Field("band_edge_color", "--band-edge-color", "цвет линии",
          "#rrggbb между полосой и кадром; пусто — посчитать по кадру", hint="#101418"),
)

LAYOUT_KEY = "monitors"               # значение из меню «раскладка…», не из секции


def keys() -> tuple[str, ...]:
    return tuple(field.key for field in FIELDS)


def options(values: dict) -> dict:
    """Заполненные поля по порядку секции; пустое поле берёт `default`.

    Молчание про полосу — это «полосы нет» (п. 4), а не движковские 40 мм,
    поэтому `--band-mm 0` уезжает всегда. Раскладки в секции нет, но её выбор
    из меню обязан доехать до движка и попасть в хеш имени.
    """
    out = {}
    for field in FIELDS:
        text = str(values.get(field.key) or "").strip() or field.default
        if text:
            out[field.key] = text
    layout = str(values.get(LAYOUT_KEY) or "").strip()
    if layout:
        out[LAYOUT_KEY] = layout
    return out


def slug(photo: Path | str) -> str:
    """Имя исходника, пригодное для файла: без слэшей, точек в начале и мусора."""
    cleaned = _JUNK.sub("-", Path(photo).stem).strip("-")
    return (cleaned[:MAX_STEM].rstrip("-")) or FALLBACK_STEM


def digest(opts: dict, photo: Path | str | None = None) -> str:
    blob = json.dumps(opts, ensure_ascii=False, sort_keys=True)
    # W-009: путь источника входит в хеш — два разных файла с одинаковым
    # именем из разных папок не перезаписывают один и тот же срез.
    if photo is not None:
        blob = f"{blob}\n{Path(photo).expanduser().resolve(strict=False)}"
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:8]


def out_name(photo: Path | str, values: dict) -> str:
    """Одни и те же настройки одного и того же фото дают одно и то же имя."""
    return f"{slug(photo)}-{digest(options(values), photo)}.png"


def out_path(cfg: Config, photo: Path | str, values: dict) -> Path:
    return cfg.sliced_path / out_name(photo, values)


def title_for(path: Path | str) -> str:
    """Показывать исходник, а не хеш настроек."""
    return _CUT_SUFFIX.sub("", Path(path).stem)


# ------------------------------------------------------------- листание папки


IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tif", ".tiff")


def is_image(path: Path | str) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXT


def _natural(text: str) -> list:
    """Числа внутри имени сравниваются числами: `IMG_2` раньше `IMG_10`."""
    return [int(part) if part.isdigit() else part.casefold()
            for part in re.split(r"(\d+)", text)]


def listing(folder: Path | str) -> list[Path]:
    """Фото папки одним разом: мусор отброшен, порядок зафиксирован (`pickImages`).

    Сортировка здесь, а не на каждом шаге: шаг идёт по индексу, и пересортировка
    после «›» сдвинула бы кадр на позицию вперёд.
    """
    path = Path(folder)
    if path.is_file():
        return [path] if is_image(path) else []
    if not path.is_dir():
        return []
    try:
        found = [p for p in path.iterdir() if p.is_file() and is_image(p)]
    except OSError:
        return []
    found.sort(key=lambda p: _natural(p.name))
    return found


def step(index: int, count: int, delta: int) -> int:
    """Шаг по кругу, как `stepFile`: из первой фотографии — в последнюю."""
    if count <= 0:
        return 0
    return (index + delta + count) % count


def count_label(index: int, count: int, folder: Path | str | None) -> str:
    """Счётчик `srcLabel`: позиция, число и название источника словами."""
    if count <= 0:
        return "картинок не выбрано"
    where = "без папки" if folder is None else Path(folder).name
    return f"{index + 1}/{count} · {where}"


def cut(cfg: Config, photo: Path | str, values: dict) -> tuple[Path, dict]:
    """Один вызов `wallfit fit`; возвращает путь холста и отчёт движка.

    Отказ (rc 8 кадрирование, 4 геометрия, 7 нет xrandr) летит наружу теми же
    словами, что печатает CLI: `WallfitRefused` / `WallfitGeometry`.
    """
    opts = options(values)
    monitors = opts.pop("monitors", None)
    out = out_path(cfg, photo, values)
    out.parent.mkdir(parents=True, exist_ok=True)
    report = wallfit.fit(Path(photo), out,
                         monitors=Path(monitors) if monitors else None, **opts)
    return out, report
