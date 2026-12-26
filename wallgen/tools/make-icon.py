#!/usr/bin/env python3
"""Сборка иконки WallGen из собственного движка: экран с процедурными обоями.

Запуск:  python3 tools/make-icon.py
Результат: wallgen_app/assets/wallgen-256.png и его копия в ~/.local/share/icons.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wallgen_app.engine import Layout, Monitor, render  # noqa: E402
from wallgen_app.wallfit import Desk, PanelDesk  # noqa: E402

SIZE = 256
SCALE = 4  # суперсемплинг: рисуем в 4 раза крупнее, уменьшаем один раз в конце
SURFACE = (23, 26, 33, 255)
SCREEN_EDGE = (35, 40, 51, 255)
ACCENT = (76, 195, 138, 255)

SCREEN_X, SCREEN_Y = 20, 20
SCREEN_W, SCREEN_H = SIZE - 40, SIZE - 62


def rounded_mask(w: int, h: int, radius: int) -> Image.Image:
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    return mask


def build() -> Image.Image:
    w, h = SCREEN_W * SCALE, SCREEN_H * SCALE
    # W-014: engine.render требует desk в Layout; миллиметры 1 px = 1 мм.
    desk = Desk(
        canvas_w=w, canvas_h=h, left_mm=0.0, top_mm=0.0,
        width_mm=float(w), height_mm=float(h),
        panels=(PanelDesk(
            name="icon",
            mm_rect=(0.0, 0.0, float(w), float(h)),
            canvas=(0, 0, w, h),
            px_per_mm=(1.0, 1.0),
            bezel_mm=0.0,
            top_mm=None,
        ),),
    )
    layout = Layout(w, h, (Monitor("icon", 0, 0, w, h),), desk=desk)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir) / "wallpaper.png"
        render("aurora", 20261031, tmp, layout=layout, comfort=False)
        with Image.open(tmp) as opened:
            wallpaper = opened.convert("RGB")

    canvas = Image.new("RGBA", (SIZE * SCALE, SIZE * SCALE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    # корпус
    canvas.paste(
        Image.new("RGBA", (SIZE * SCALE, SIZE * SCALE), SURFACE),
        (0, 0),
        rounded_mask(SIZE * SCALE, SIZE * SCALE, 48 * SCALE),
    )

    # экран с обоями
    canvas.paste(
        wallpaper.convert("RGBA"),
        (SCREEN_X * SCALE, SCREEN_Y * SCALE),
        rounded_mask(w, h, 12 * SCALE),
    )
    draw.rounded_rectangle(
        (
            (SCREEN_X - 1) * SCALE,
            (SCREEN_Y - 1) * SCALE,
            (SCREEN_X + SCREEN_W) * SCALE,
            (SCREEN_Y + SCREEN_H) * SCALE,
        ),
        radius=12 * SCALE,
        outline=SCREEN_EDGE,
        width=2 * SCALE,
    )

    # подставка
    stand_y = (SCREEN_Y + SCREEN_H + 12) * SCALE
    draw.rounded_rectangle(
        ((SIZE // 2 - 34) * SCALE, stand_y, (SIZE // 2 + 34) * SCALE, stand_y + 8 * SCALE),
        radius=4 * SCALE,
        fill=SURFACE,
    )

    # индикатор активности
    dot = (SCREEN_X + 12) * SCALE
    draw.ellipse(
        (dot, stand_y, dot + 12 * SCALE, stand_y + 12 * SCALE), fill=ACCENT
    )

    return canvas.resize((SIZE, SIZE), Image.Resampling.LANCZOS)


def main() -> int:
    icon = build()
    repo = ROOT / "wallgen_app" / "assets" / "wallgen-256.png"
    repo.parent.mkdir(parents=True, exist_ok=True)
    icon.save(repo)

    share = Path.home() / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps"
    share.mkdir(parents=True, exist_ok=True)
    icon.save(share / "wallgen.png")
    print(f"иконка: {repo}")
    print(f"иконка: {share / 'wallgen.png'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
