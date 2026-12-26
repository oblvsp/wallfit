"""Рендер векторного холста: голый CLI Inkscape, затем кроп Pillow по Rect'ам панелей.

Фолбэков нет ни на одном шаге (спека §1 граница 3, развилка №8): нет бинаря,
rc != 0 или геометрия разошлась — отказ вслух, PNG «на авось» не пишется.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from PIL import Image, PngImagePlugin

from . import vector_engine

CANVAS = (vector_engine.CANVAS_W, vector_engine.CANVAS_H)


def _safe_component(name: str) -> str:
    """Безопасная часть имени файла (W-012): без слэшей, `..` и мусора."""
    import re

    cleaned = re.sub(r"[^0-9A-Za-z_\u0400-\u04FF.-]+", "-", str(name)).strip(".-")
    return cleaned or "panel"

# Источник истины SVG — каталог данных приложения (спека §1, развилка №6). Это НЕ
# `cfg.vector_path`: там живут PNG-кадры библиотеки. Два каталога разделены намеренно,
# уборка библиотеки SVG не удаляет (спека §6).
_DATA_HOME = Path(
    os.environ.get("XDG_DATA_HOME")
    if os.environ.get("XDG_DATA_HOME", "").startswith("/")
    else Path.home() / ".local" / "share"
)
SVG_DIR = _DATA_HOME / "wallgen-app" / "vector"


class InkscapeMissing(RuntimeError):
    pass


class RenderRefused(RuntimeError):
    pass


def find_inkscape() -> Path:
    which = shutil.which("inkscape")
    if not which:
        raise InkscapeMissing(
            "inkscape не найден в PATH: рендер векторных обоев невозможен, "
            "фолбэка на librsvg или Pillow нет. Пакет: apt install inkscape")
    return Path(which)


def render_canvas(svg: Path, out: Path) -> float:
    # Холст предыдущего провала обязан исчезнуть до запуска: иначе проверка
    # «файл создан» ниже засчитывает устаревший кадр как свежий рендер.
    out.unlink(missing_ok=True)
    # W-011: путь экспорта — отдельным флагом, а не внутри строки действий:
    # `;`/`:` в имени каталога не разрывают список действий Inkscape. Пишем во
    # временное имя и заменяем цель только при успехе.
    tmp = out.with_name(f".{out.name}.{os.getpid()}.{time.monotonic_ns()}.png")
    tmp.unlink(missing_ok=True)
    t0 = time.monotonic()
    try:
        proc = subprocess.run(
            [str(find_inkscape()),
             "--export-type=png",
             f"--export-filename={tmp}",
             "--actions=select-all;export-do",
             str(svg)],
            capture_output=True, text=True)
        if proc.returncode != 0:
            raise RenderRefused(
                f"inkscape, rc {proc.returncode}: {(proc.stderr or '').strip()}\n"
                f"источник: {svg}")
        if not tmp.is_file():
            raise RenderRefused(f"inkscape отработал (rc 0), но файл не создан: {out}")
        os.replace(tmp, out)
    finally:
        tmp.unlink(missing_ok=True)
    return time.monotonic() - t0


def crop_panels(canvas: Path, desk, out_dir: Path, pnginfo=None,
                stem: str | None = None) -> tuple[Path, ...]:
    """Кроп холста по пиксельным Rect'ам панелей. Размер не сошёлся — отказ, не «обрезать что есть».

    `stem` задаёт имя кадра `<slug>-<панель>_desk.png`; без него берётся имя холста,
    а промежуточный холст называется `<slug>_canvas.png`, поэтому суффикс `_canvas`
    в именах кадров был бы мусором.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    base = stem or canvas.stem
    written: list[Path] = []
    try:
        with Image.open(canvas) as im:
            if im.size != CANVAS:
                raise RenderRefused(f"холст {im.size} != {CANVAS}: кроп по панелям "
                                    "не имеет смысла, геометрия изменилась между рендером и кропом")
            for panel in desk.panels:
                x, y, w, h = panel.canvas
                # W-012: имя панели из probe --json санитизируется, а итоговый
                # путь обязан остаться внутри out_dir.
                safe_panel = _safe_component(panel.name)
                path = out_dir / f"{base}-{safe_panel}_desk.png"
                root = out_dir.resolve()
                if not path.resolve().is_relative_to(root):
                    raise RenderRefused(
                        f"имя панели {panel.name!r} уводит кадр из {out_dir}")
                im.crop((x, y, x + w, y + h)).save(path, "PNG", pnginfo=pnginfo)
                written.append(path)
    except BaseException:
        # Частичные кадры провалившегося рендера убираются: прибор приёмки берёт
        # glob("*desk.png") и не отличает валидный кадр от обронка предыдущего прогона.
        for p in written:
            p.unlink(missing_ok=True)
        raise
    return tuple(written)


def render_desk(slug: str, desk, out_dir: Path, seed: int = 0, style: str | None = None,
                svg_dir: Path | None = None) -> dict:
    scene = vector_engine.SCENES.get(slug)
    if scene is None:
        raise vector_engine.SceneError(f"сюжет {slug!r} не найден в реестре из 30")
    out_dir.mkdir(parents=True, exist_ok=True)
    src_dir = svg_dir or SVG_DIR
    src_dir.mkdir(parents=True, exist_ok=True)
    # seed=0 сохраняет принятые имена библиотеки; варианты получают суффикс, чтобы не перезатирать кадр.
    name = slug if seed == 0 else f"{slug}-{seed & 0xFFFFFFFF:08x}"
    svg = src_dir / f"{name}.svg"
    svg.write_text(vector_engine.build_svg(slug, desk, seed=seed), encoding="utf-8")
    canvas = out_dir / f"{name}_canvas.png"
    try:
        export_s = render_canvas(svg, canvas)
        meta = PngImagePlugin.PngInfo()
        meta.add_text("wallgen.style", style or slug)
        meta.add_text("wallgen.seed", str(seed))
        panels = crop_panels(canvas, desk, out_dir, pnginfo=meta, stem=name)
    finally:
        # Промежуточный холст не переживает ни успех, ни отказ: устаревший кадр в out_dir
        # — это обманка для проверки «файл создан» в render_canvas и мусор для приёмки.
        canvas.unlink(missing_ok=True)
    return {"svg": svg, "panels": panels,
            "metrics": {"export_s": round(export_s, 3),
                        "svg_bytes": svg.stat().st_size,
                        "primitives": vector_engine.primitive_count(svg.read_text())}}
