"""Адаптер поверх бинаря wallfit — единственный источник миллиметров в приложении.

Правила, ради которых этот файл существует:
— честные мм живут в файле раскладки, и каждый вызов несёт --monitors;
— файл отстал от живого стола хотя бы на пиксель — отказ, а не тихий рендер;
— фолбэка на python-геометрию нет: без бинаря не рисуем ничего похожего на стол.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from .engine import DeskGeometryError

if TYPE_CHECKING:
    from .engine import Layout

_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME")
                  if os.environ.get("XDG_DATA_HOME", "").startswith("/")
                  else Path.home() / ".local" / "share")
LAYOUT_JSON = _DATA_HOME / "wallgen-app" / "live-layout.json"
FRESHNESS_TOL_PX = 1
# rc движка (src/error.rs:44-49): 4 и 7 — это «стола нет», остальное — отказ по входу.
_RC_GEOMETRY = (4, 7)


class WallfitMissing(RuntimeError):
    """Бинарь wallfit не найден. Фолбэка на python-геометрию нет намеренно."""


class WallfitRefused(RuntimeError):
    """Движок отказался рисовать: rc и его текст сохранены, GUI показывает слово CLI."""

    def __init__(self, rc: int, message: str):
        super().__init__(f"wallfit, rc {rc}: {message}")
        self.rc, self.message = rc, message


class WallfitGeometry(DeskGeometryError):
    """Стол посчитать нельзя: нет xrandr, нет файла раскладки, файл устарел.

    Наследник DeskGeometryError намеренно: отказов «стола нет» в WallGen ровно один
    класс (engine.py:357), его ловят cli.py, service.py и tests/test_cli_refusal.py.
    Новый отдельный класс заставил бы переписывать все три места ради слияния, а
    приёмка §8 требует ровно тех же слов отказа, что печатает CLI.
    """

    def __init__(self, rc: int, message: str):
        super().__init__(f"wallfit, rc {rc}: {message}")
        self.rc, self.message = rc, message


@dataclass(frozen=True)
class PanelDesk:
    name: str
    mm_rect: tuple[float, float, float, float]      # left, top, width, height
    canvas: tuple[int, int, int, int]               # x, y, w, h
    px_per_mm: tuple[float, float]
    bezel_mm: float
    top_mm: float | None


@dataclass(frozen=True)
class Desk:
    canvas_w: int
    canvas_h: int
    left_mm: float
    top_mm: float
    width_mm: float
    height_mm: float
    panels: tuple[PanelDesk, ...]
    raw: dict = field(default_factory=dict)   # неразобранный ответ probe --json, для сверки §8

    @property
    def aspect(self) -> float:
        return self.width_mm / max(1e-6, self.height_mm)


def find_binary() -> Path:
    """WALLFIT_BIN → PATH → target/release движка этого же дерева."""
    env = os.environ.get("WALLFIT_BIN")
    if env:
        cand = Path(env).expanduser()
        if cand.exists():
            return cand
        raise WallfitMissing(
            f"wallfit не найден по WALLFIT_BIN={env}. Соберите: cargo build --release")
    which = shutil.which("wallfit")
    if which:
        return Path(which)
    root = Path(__file__).resolve().parents[2]        # <корень репозитория>/wallgen/wallgen_app/
    cand = root / "target" / "release" / "wallfit"
    if cand.exists():
        return cand
    raise WallfitMissing(
        f"wallfit не найден (искали {cand}). Соберите: cargo build --release")


def monitors_file() -> Path:
    """Файл раскладки. По умолчанию — живой дамп стола, переопределение — WALLFIT_MONITORS."""
    return Path(os.path.expanduser(os.environ.get("WALLFIT_MONITORS") or LAYOUT_JSON))


def _run(args: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run([str(find_binary()), *args], capture_output=True, text=True)
    return proc.returncode, proc.stdout, proc.stderr


def _call_json(args: list[str]) -> dict:
    rc, out, err = _run(args)
    if rc != 0:
        text = (err or out).strip() or f"пустой вывод (rc {rc})"
        raise (WallfitGeometry if rc in _RC_GEOMETRY else WallfitRefused)(rc, text)
    try:
        return json.loads(out)
    except ValueError as exc:
        raise WallfitGeometry(4, f"wallfit {' '.join(args[:1])} отдал не JSON: {exc}") from None


def _positions(raw: dict) -> dict[str, tuple[int, int]]:
    if not isinstance(raw, dict):
        raise ValueError("ожидался JSON-объект раскладки")
    monitors = raw.get("monitors") or []
    if not isinstance(monitors, list):
        raise ValueError("monitors должен быть списком")
    out: dict[str, tuple[int, int]] = {}
    for m in monitors:
        if not isinstance(m, dict) or "name" not in m:
            raise ValueError("у монитора нет поля name")
        try:
            out[str(m["name"])] = (int(m["x"]), int(m["y"]))
        except (KeyError, TypeError, ValueError):
            raise ValueError(
                f"монитор {m.get('name')!r}: нужны целые x и y"
            ) from None
    return out


def check_freshness(declared: dict, live: dict) -> list[str]:
    """Список претензий к файлу раскладки; пусто — файл свеж."""
    bad = []
    for name, (x, y) in declared.items():
        if name not in live:
            bad.append(f"{name}: в файле раскладки есть, живьём не подключён")
            continue
        lx, ly = live[name]
        dx, dy = abs(x - lx), abs(y - ly)
        if max(dx, dy) >= FRESHNESS_TOL_PX:
            bad.append(f"{name}: файл {x}+{y}, живой стол {lx}+{ly}, расхождение {dx} px по x и {dy} px по y")
    for name in live:
        if name not in declared:
            bad.append(f"{name}: живой стол знает этот монитор, файл раскладки — нет")
    return bad


def _guard(monitors: Path) -> None:
    """Свежесть файла против живого стола. Парсер xrandr в python не заводим: живой
    стол берём из того же движка, но без --monitors (правило §2 — мм в python не выводятся)."""
    if not monitors.exists():
        raise WallfitGeometry(4, f"нет файла раскладки {monitors}. Переснимите: "
                                 f"wallfit probe -o {monitors}")
    declared = _positions(_call_json(["probe", "--json"]))
    try:
        file_raw = json.loads(monitors.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise WallfitGeometry(
            4, f"файл раскладки {monitors} не читается: {exc}"
        ) from None
    try:
        file_positions = _positions(file_raw)
    except (KeyError, TypeError, ValueError) as exc:
        raise WallfitGeometry(
            4, f"файл раскладки {monitors}: битый формат: {exc}"
        ) from None
    bad = check_freshness(file_positions, declared)
    if bad:
        raise WallfitGeometry(4, "файл раскладки отстаёт от живого стола: " + "; ".join(bad) +
                              f". Переснимите: wallfit probe -o {monitors}")


def parse_desk(raw: dict) -> Desk:
    if not isinstance(raw, dict):
        raise WallfitGeometry(4, "ответ wallfit probe --json: ожидался объект")
    try:
        desk, canvas = raw["desk"], raw["canvas"]
        scalars = {m["name"]: m for m in raw.get("monitors") or []}
        panels = []
        for p in desk["panels"]:
            src = scalars[p["name"]]
            panels.append(PanelDesk(
                name=p["name"],
                mm_rect=tuple(float(v) for v in p["mm_rect"]),
                canvas=(p["canvas"]["x"], p["canvas"]["y"], p["canvas"]["w"], p["canvas"]["h"]),
                px_per_mm=tuple(src["px_per_mm"]),
                bezel_mm=float(src["bezel_mm"]),
                top_mm=None if src.get("top_mm") is None else float(src["top_mm"]),
            ))
        return Desk(canvas_w=canvas["w"], canvas_h=canvas["h"],
                    left_mm=float(desk["left_mm"]), top_mm=float(desk["top_mm"]),
                    width_mm=float(desk["width_mm"]), height_mm=float(desk["height_mm"]),
                    panels=tuple(panels), raw=raw)
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        raise WallfitGeometry(
            4, f"ответ wallfit probe --json не разобран: {exc}"
        ) from None


def probe(monitors: Path | None = None) -> Desk:
    path = monitors_file() if monitors is None else Path(monitors)
    _guard(path)
    return parse_desk(_call_json(["probe", "--json", "--monitors", str(path)]))


def write_layout(path: Path | None = None) -> Path:
    """Переснять стол: `wallfit probe -o <файл>`; возвращает путь снимка.

    Миллиметры считаем не здесь: файл пишет движок, иначе в приложении завёлся бы
    второй источник раскладки.

    `probe` пишет во временный файл рядом, а существующий снимок заменяется
    только при успехе: неудачный probe не должен удалять последний валидный
    снимок раскладки (W-003).
    """
    out = Path(path) if path else monitors_file()
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f"{out.name}.{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)
    rc, _stdout, err = _run(["probe", "-o", str(tmp)])
    if rc != 0 or not tmp.is_file():
        tmp.unlink(missing_ok=True)
        detail = (err or "").strip() or f"файл не записан (rc {rc})"
        raise WallfitGeometry(rc, f"wallfit probe -o {out}: {detail}")
    tmp.replace(out)
    return out


def fit(photo: Path, out: Path, monitors: Path | None = None, **опции) -> dict:
    path = monitors_file() if monitors is None else Path(monitors)
    _guard(path)
    args = ["fit", "--json", "--monitors", str(path), "--input", str(photo), "--out", str(out)]
    args += _option_args(опции)
    return _call_json(args)


_FLAG = {
    "config": "--config", "bezels": "--bezels", "focus": "--focus",
    "gravity": "--gravity", "shift": "--shift", "mm_per_px": "--mm-per-px",
    "allow_upscale": "--allow-upscale", "band_mm": "--band-mm",
    "band_color": "--band-color", "band_edge_color": "--band-edge-color",
    "preview": "--preview", "preview_px_per_mm": "--preview-px-per-mm",
}

def _option_args(opts: dict) -> list[str]:
    out = []
    for key, value in opts.items():
        if value is None:
            continue
        if key not in _FLAG:
            raise WallfitRefused(3, f"опция {key} движком не предусмотрена")
        out += [_FLAG[key], str(value)]
    return out


def layout(desk: Desk | None = None) -> Layout:
    """Layout, у которого миллиметры взяты из probe --json, а не выведены из пикселей.

    Ни рамок, ни верхов в аргументах нет: их применяет движок, читая тот же
    config.json (§2) — вторая копия этих чисел в python была бы второй источник
    правды, а слияние затем и делается, чтобы источник был один.
    """
    from .engine import Layout, Monitor
    d = probe() if desk is None else desk
    monitors = tuple(
        Monitor(name=p.name, x=p.canvas[0], y=p.canvas[1], w=p.canvas[2], h=p.canvas[3],
                mm_w=p.mm_rect[2], mm_h=p.mm_rect[3],
                bezel_mm=p.bezel_mm, top_mm=p.top_mm)
        for p in d.panels
    )
    return Layout(width=d.canvas_w, height=d.canvas_h, monitors=monitors, desk=d)
