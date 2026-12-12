"""Рендер векторного холста: голый CLI Inkscape, затем кроп Pillow по Rect'ам панелей.

Фолбэков нет ни на одном шаге (спека §1 граница 3, развилка №8): нет бинаря,
rc != 0 или геометрия разошлась — отказ вслух, PNG «на авось» не пишется.
"""
from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

from PIL import Image, PngImagePlugin

from . import vector_engine

CANVAS = (vector_engine.CANVAS_W, vector_engine.CANVAS_H)

# Источник истины SVG — каталог данных приложения (спека §1, развилка №6). Это НЕ
# `cfg.vector_path`: там живут PNG-кадры библиотеки. Два каталога разделены намеренно,
# уборка библиотеки SVG не удаляет (спека §6).
SVG_DIR = Path("~/.local/share/wallgen-app/vector").expanduser()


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
    t0 = time.time()
    proc = subprocess.run(
        [str(find_inkscape()),
         f"--actions=select-all;export-type:png;export-filename:{out};export-do",
         str(svg)],
        capture_output=True, text=True)
    if proc.returncode != 0:
        raise RenderRefused(f"inkscape, rc {proc.returncode}: {(proc.stderr or '').strip()}\n"
                            f"источник: {svg}")
    if not out.is_file():
        raise RenderRefused(f"inkscape отработал (rc 0), но файл не создан: {out}")
    return time.time() - t0


def crop_panels(canvas: Path, desk, out_dir: Path, pnginfo=None,
                stem: str | None = None) -> tuple[Path, ...]:
    """Кроп холста по пиксельным Rect'ам панелей. Размер не сошёлся — отказ, не «обрезать что есть».

    `stem` задаёт имя кадра `<slug>-<панель>_desk.png`; без него берётся имя холста,
    а промежуточный холст называется `<slug>_canvas.png`, поэтому суффикс `_canvas`
    в именах кадров был бы мусором.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    base = stem or canvas.stem
    with Image.open(canvas) as im:
        if im.size != CANVAS:
            raise RenderRefused(f"холст {im.size} != {CANVAS}: кроп по панелям "
                                "не имеет смысла, геометрия изменилась между рендером и кропом")
        out = []
        for panel in desk.panels:
            x, y, w, h = panel.canvas
            path = out_dir / f"{base}-{panel.name}_desk.png"
            im.crop((x, y, x + w, y + h)).save(path, "PNG", pnginfo=pnginfo)
            out.append(path)
        return tuple(out)


def render_desk(slug: str, desk, out_dir: Path, seed: int = 0, style: str | None = None,
                svg_dir: Path | None = None) -> dict:
    scene = vector_engine.SCENES.get(slug)
    if scene is None:
        raise vector_engine.SceneError(f"сюжет {slug!r} не найден в реестре из 30")
    out_dir.mkdir(parents=True, exist_ok=True)
    src_dir = svg_dir or SVG_DIR
    src_dir.mkdir(parents=True, exist_ok=True)
    svg = src_dir / f"{slug}.svg"
    svg.write_text(vector_engine.build_svg(slug, desk), encoding="utf-8")
    canvas = out_dir / f"{slug}_canvas.png"
    export_s = render_canvas(svg, canvas)
    meta = PngImagePlugin.PngInfo()
    meta.add_text("wallgen.style", style or slug)
    meta.add_text("wallgen.seed", str(seed))
    panels = crop_panels(canvas, desk, out_dir, pnginfo=meta, stem=slug)
    canvas.unlink(missing_ok=True)
    # Промежуточный холст удалён, поэтому в контракте его пути нет: возвращаются
    # только источник истины и кадры панелей.
    return {"svg": svg, "panels": panels,
            "metrics": {"export_s": round(export_s, 3),
                        "svg_bytes": svg.stat().st_size,
                        "primitives": vector_engine.primitive_count(svg.read_text())}}