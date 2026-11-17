#!/usr/bin/env python3
"""Стол у WallGen и у wallfit обязан выходить одинаковым.

Сверяется согласованность двух приложений, а не истинность: оба читают один
`~/.config/wallgen-app/config.json` и один `xrandr`, так что расходится они
начинают ровно тогда, когда кто-то из них снова выводит вертикаль из строк канвы.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from wallgen_app.engine import desk_geometry
from wallgen_app.service import layout_for
from wallgen_app.settings import load_config

WALLFIT = os.environ.get(
    "WALLFIT_BIN", str(ROOT.parent / "WallPaperExtend" / "target" / "release" / "wallfit")
)
TOL = 1e-6


def ours():
    desk = desk_geometry(layout_for(load_config()))
    if desk is None:
        raise SystemExit("у WallGen нет физической раскладки — сверять нечего")
    rows = {
        p.monitor.name: (p.left_mm, p.top_mm, p.width_mm, p.height_mm)
        for p in desk.panels
    }
    return rows, desk.width_mm, desk.height_mm


def theirs():
    out = subprocess.run(
        [WALLFIT, "probe", "--json"], capture_output=True, text=True, timeout=30
    )
    if out.returncode != 0:
        raise SystemExit(
            "wallfit probe не запустился (rc %d): %s"
            % (out.returncode, out.stderr.strip()[:200])
        )
    desk = json.loads(out.stdout)["desk"]
    rows = {p["name"]: tuple(float(v) for v in p["mm_rect"]) for p in desk["panels"]}
    return rows, desk["width_mm"], desk["height_mm"]


def main() -> int:
    if not os.path.isfile(WALLFIT) or not os.access(WALLFIT, os.X_OK):
        print(f"НЕ ПРОВЕРЕНО: нет исполняемого wallfit по {WALLFIT}")
        return 3
    mine, mw, mh = ours()
    other, ow, oh = theirs()
    bad = 0
    if abs(mw - ow) > TOL or abs(mh - oh) > TOL:
        bad += 1
    print(
        "стол: WallGen %.4f x %.4f мм | wallfit %.4f x %.4f мм | дельта %.6f x %.6f"
        % (mw, mh, ow, oh, mw - ow, mh - oh)
    )
    for name in sorted(set(mine) | set(other)):
        a, b = mine.get(name), other.get(name)
        if a is None or b is None:
            bad += 1
            print(f"  {name:8s} есть только в одном приложении: {a} против {b}")
            continue
        delta = [x - y for x, y in zip(a, b)]
        if any(abs(d) > TOL for d in delta):
            bad += 1
            verdict = "РАСХОЖДЕНИЕ"
        else:
            verdict = "ок"
        print(
            "  %-8s лев %-8.3f верх %-8.3f → wallfit %.3f %.3f — %s (дельта %.6f %.6f)"
            % (name, a[0], a[1], b[0], b[1], verdict, delta[0], delta[1])
        )
    if bad:
        print(f"ИТОГ: геометрия разошлась в {bad} позициях (допуск {TOL} мм).")
        return 1
    print(f"ИТОГ: стол одинаковый у обоих приложений (допуск {TOL} мм).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
