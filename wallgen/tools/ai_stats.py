#!/usr/bin/env python3
"""Зерно, контраст и верность сцены для кадров WallAI.

Методика — ровно архивная (`grain_probe.py` в `oboi-tri-flat2-30-2026-12-01`): центральный
кроп 512, mean|лапласиан|, std, p95−p5; сравнение base↔ref — как `compose_tri.diff_metrics`
(448×256, средняя |разница| и доля пикселей выше 8). numpy здесь живёт только в инструменте:
приложение остаётся на одном Pillow, а `ImageFilter.Kernel` знаковый лапласиан в режиме «F»
не пропускает (проверено 10.12).

Запуск: python3 tools/ai_stats.py <папка с jpg> [--diff]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

CROP = 512
LAP = np.array([[0.0, 1.0, 0.0], [1.0, -4.0, 1.0], [0.0, 1.0, 0.0]])
DIFF_TO = (448, 256)


def stats(path: Path) -> dict:
    with Image.open(path) as handle:
        im = handle.convert("L")
    w, h = im.size
    side = min(w, h, CROP)
    a = np.asarray(im.crop(((w - side) // 2, (h - side) // 2,
                            (w + side) // 2, (h + side) // 2)), dtype=np.float64)
    p = np.pad(a, 1, mode="reflect")
    lap = sum(LAP[r, c] * p[r:r + a.shape[0], c:c + a.shape[1]]
              for r in range(3) for c in range(3))
    return {"size": [w, h],
            "grain": round(float(np.mean(np.abs(lap))), 2),
            "std": round(float(a.std()), 1),
            "spread": round(float(np.percentile(a, 95) - np.percentile(a, 5)), 1)}


def diff(base: Path, ref: Path) -> dict:
    def small(path: Path) -> np.ndarray:
        with Image.open(path) as handle:
            return np.asarray(handle.convert("RGB").resize(DIFF_TO), dtype=np.float64)
    d = np.abs(small(base) - small(ref))
    return {"diff_mean": round(float(d.mean()), 2),
            "diff_frac_gt8_pct": round(float((d.mean(axis=2) > 8).mean()) * 100.0, 1)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--diff", action="store_true")
    args = ap.parse_args()
    files = sorted(args.folder.rglob("*.jpg"))
    if not files:
        print(f"нет jpg в {args.folder}", file=sys.stderr)
        return 1
    for path in files:
        row = {"file": path.name, **stats(path)}
        if args.diff and path.name.endswith("-ref.jpg"):
            base = path.with_name(path.name[: -len("ref.jpg")] + "base.jpg")
            if base.is_file():
                row.update(diff(base, path))
        print(json.dumps(row, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
