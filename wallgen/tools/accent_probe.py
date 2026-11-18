#!/usr/bin/env python3
"""Считает, как каждый из 20 пресетов расходует палитру, и рисует кадры до/после.

Запуск:  python3 wallgen/tools/accent_probe.py [--variants v1,v3] [--frames 09-glenz,15-petscii,17-vu]
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import re
import sys
from pathlib import Path

from PIL import Image  # noqa: E402  -- нужен только для --dump-frames

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from wallgen_app import classic, palettes, wallfit   # noqa: E402
from wallgen_app.classic import Geometry              # noqa: E402


def dump_frames(slug, tech, pal, roles, geo, variants, tag, out_dir):
    """До/после по каждому варианту: {slug}-{variant}-{before|after}.png, 4x NEAREST."""
    w, h = geo.low(0)
    for vslug in variants.split(","):
        im = Image.frombytes("RGB", (w, h), b"".join(bytes(r) for r in render(tech, pal, geo)))
        im = im.resize((w * 4, h * 4), Image.Resampling.NEAREST)
        im.save(out_dir / f"{slug}-{vslug}-before.png")
        if roles:
            im2 = Image.frombytes(
                "RGB", (w, h),
                b"".join(bytes(r) for r in render(tech, ink(pal, roles, palettes.get(vslug)), geo)))
            im2 = im2.resize((w * 4, h * 4), Image.Resampling.NEAREST)
            im2.save(out_dir / f"{slug}-{vslug}-after.png")
    print(f"frames: {tag} -> {out_dir}")


def uses(fn):
    """(число ramp-вызовов, список выражений внутри pal[...]) без строки def."""
    body = "\n".join(inspect.getsource(fn).splitlines()[1:])
    return len(re.findall(r"ramp\(pal", body)), re.findall(r"pal\[([^\]]+)\]", body)


def geo_fixture():
    """Три панели из записанного `probe --json` (задача 2), буфер ~240 px по ширине."""
    raw = json.loads((ROOT / "tests" / "fixtures" / "probe-three.json")
                     .read_text(encoding="utf-8"))
    return Geometry.from_desk(wallfit.parse_desk(raw))


def ink(pal, roles, variant):
    """Подмена объявленных индексов; длина и порядок списка сохраняются."""
    out = list(pal)
    for idx, token in roles.items():
        out[int(idx)] = variant.rgb(token)
    assert len(out) == len(pal), "число цветов поменялось — узнаваемость сломана"
    return out


def render(tech, pal, geo, seed=7):
    w, h = geo.low(0)
    return classic.TECH[tech](w, h, seed, 0, pal, geo)


def md5_rows(rows):
    h = hashlib.md5()
    for r in rows:
        h.update(bytes(r))
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", default="v1,v3")
    ap.add_argument("--frames", default="09-glenz,15-petscii,17-vu")
    ap.add_argument("--roles", default="{}", help="json: slug -> {index: token}")
    ap.add_argument("--dump-frames", action="store_true",
                    help="сохранить PNG до/после для --frames в --out-dir")
    ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parent.parent.parent
                                             / "docs" / "superpowers" / "tables" / "accent-frames"))
    args = ap.parse_args()
    roles_all = json.loads(Path(args.roles).read_text(encoding="utf-8")) if args.roles != "{}" \
        else json.loads(args.roles)
    out_dir = Path(args.out_dir)
    if args.dump_frames:
        out_dir.mkdir(parents=True, exist_ok=True)
    geo = geo_fixture()
    print(f"{'slug':14s} {'палитра':7s} {'n':>3s} {'ramp':>4s} {'индексы':28s} объявляет")
    for slug, title, tech, pal in classic.PRESETS:
        r, idx = uses(classic.TECH[tech])
        roles = {int(k): v for k, v in (roles_all.get(slug) or {}).items()}
        base = md5_rows(render(tech, pal, geo))
        if args.dump_frames and slug in args.frames.split(","):
            dump_frames(slug, tech, pal, roles, geo, args.variants, slug, out_dir)
        marks = []
        for vslug in args.variants.split(","):
            if roles:
                marks.append(f"{vslug}=" + md5_rows(
                    render(tech, ink(pal, roles, palettes.get(vslug)), geo))[:8])
        print(f"{slug:14s} {pal.__class__.__name__:7s} {len(pal):3d} {r:4d} "
              f"{str(idx):28s} {'да' if roles else 'нет'}  {' '.join(marks)}  base={base[:8]}")


if __name__ == "__main__":
    main()
