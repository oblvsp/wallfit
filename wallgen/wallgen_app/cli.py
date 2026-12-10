"""Командный интерфейс WallGen."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import ai, desktop, service, wallfit
from .engine import STYLES, Layout, contact_sheet
from .settings import load_config, save_config


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_generate(args):
    cfg = load_config()
    # `all` — стили того режима, который стоит в конфиге: в classic список другой,
    # и modern-слаг там стал бы «неизвестным классическим пресетом».
    styles = list(service.styles_for(cfg.mode)) if args.style == "all" else [args.style]
    results = []
    for style in styles:
        res = service.generate(
            cfg, style, seed=args.seed, apply_after=args.apply and len(styles) == 1
        )
        results.append(res)
        print(
            f"{style:12s} {res['elapsed']:5.2f}s  {res['size']/1024:6.0f} KiB  "
            f"средняя {res['metrics']['mean']:5.1f}  p95 {res['metrics']['p95']:6.1f}  "
            f"{res['path']}"
        )
    if args.sheet:
        paths = [Path(r["path"]) for r in results]
        out = contact_sheet(paths, Path(args.sheet))
        print("контактный лист:", out)
    return 0


def cmd_list(args):
    cfg = load_config()
    items = service.library(cfg)
    if args.kind != "all":
        items = [i for i in items if i.mode == args.kind]
    current = desktop.current_path()
    for i in items:
        mark = "*" if current and i.path.resolve() == current.resolve() else " "
        print(f"{mark} {i.mode:8s} {i.title:22s} {i.path.name}")
    print(f"всего: {len(items)}")
    return 0


def cmd_apply(args):
    cfg = load_config()
    path = Path(args.path).expanduser()
    if not path.exists():
        print("нет такого файла:", path, file=sys.stderr)
        return 1
    uri = service.apply_path(cfg, path)
    print("применено:", uri)
    return 0


def cmd_tick(args):
    cfg = load_config()
    res = service.tick(cfg)
    _print(res)
    return 0


def cmd_status(args):
    st = service.status()
    if args.json:
        _print(st)
        return 0
    print("текущий фон:", st["current_uri"])
    print("полотно:", st["layout"]["width"], "x", st["layout"]["height"])
    print(
        "всего обоев: %d (современных %d, классических %d)"
        % (st["total"], st["modern"], st["classic"])
    )
    print("последние показы:")
    for h in st["history"][-5:]:
        print("  ", time.strftime("%Y-%m-%d %H:%M", time.localtime(h.get("ts", 0))), h.get("file"))
    return 0


def cmd_restore(args):
    uri = service.restore_original()
    print("восстановлено:", uri)
    return 0


def cmd_prune(args):
    cfg = load_config()
    removed = service.prune(cfg, args.keep)
    print("удалено:", ", ".join(removed) if removed else "ничего")
    return 0


def cmd_sheet(args):
    cfg = load_config()
    items = [i for i in service.library(cfg) if i.kind == "generated"]
    out = contact_sheet([i.path for i in items], Path(args.out))
    print("контактный лист:", out)
    return 0


def _bench_one(style: str, layout: Layout, tmp: str) -> dict:
    import resource

    from . import palettes
    from .engine import apply_palette, render

    apply_palette(palettes.get(load_config().palette).tokens)
    t0 = time.perf_counter()
    res = render(style, 1234, Path(tmp) / f"{style}.png", layout=layout, comfort=True)
    dt = time.perf_counter() - t0
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
    return {
        "style": style,
        "seconds": round(dt, 3),
        "rss_mb": round(rss, 1),
        "size_kib": res.size // 1024,
        "mean": round(res.metrics["mean"], 1),
        "p95": round(res.metrics["p95"], 1),
        "icon_stdev": round(res.metrics["icon_stdev"], 1),
        "intensity": res.intensity,
    }


def cmd_bench(args):
    """Бюджет генерации: время и пиковый RSS по стилям (каждый стиль — отдельный процесс)."""
    import subprocess
    import sys
    import tempfile

    layout = service.layout_for(load_config())
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for style in STYLES:
            out = subprocess.run(
                [sys.executable, "-m", "wallgen_app.cli", "_bench-one", style, tmp],
                capture_output=True,
                text=True,
                cwd=str(Path(__file__).resolve().parent.parent),
                env={**__import__("os").environ, "PYTHONPATH": str(Path(__file__).resolve().parent.parent)},
            )
            if out.returncode != 0:
                print(out.stderr.strip()[-400:], file=sys.stderr)
                return 1
            rows.append(json.loads(out.stdout.strip().splitlines()[-1]))
    print(f"полотно {layout.width}x{layout.height}, стили: {len(rows)}")
    print(f"{'стиль':12s} {'время':>7s} {'пик RSS':>9s} {'KiB':>5s} {'средн':>6s} {'p95':>6s} {'иконки':>7s} {'k':>4s}")
    for r in rows:
        print(
            f"{r['style']:12s} {r['seconds']:6.2f}s {r['rss_mb']:7.1f}M {r['size_kib']:5d} "
            f"{r['mean']:6.1f} {r['p95']:6.1f} {r['icon_stdev']:7.1f} {r['intensity']:4.2f}"
        )
    total = sum(r["seconds"] for r in rows)
    print(f"итого {total:.2f}s на все стили, пик RSS {max(r['rss_mb'] for r in rows):.1f} МБ")
    return 0


def cmd_ai_plan(args):
    cfg = load_config()
    jobs, out = ai.make_plan(cfg, Path(args.src).expanduser(), args.batch,
                             ai.desk_sizes(wallfit.probe()),
                             panels=tuple(args.panels.split(",")), limit=args.limit)
    print(f"план: {len(jobs)} вызовов чата → {out}")
    return 0


def cmd_ai_status(args):
    got = ai.package_status(load_config(), args.batch)
    if args.json:
        _print(got)
    else:
        print(f"пакет {args.batch}: {got['jobs']} job'ов — готово {got['ok']},"
              f" отказ содержимого {got['refused']}, аварии {got['failed']},"
              f" не запускалось {got['missing']}")
    return 0


def cmd_ai_pack(args):
    cfg = load_config()
    only = {int(s) for s in args.only.split(",")} if args.only else None
    lines, failed = ai.pack_batch(cfg, args.batch, wallfit.probe(), only=only,
                                  dry=args.dry_run,
                                  max_crop=args.max_crop if args.max_crop is not None
                                  else ai.MAX_CROP)
    for line in lines:
        if line.startswith("ошибка:"):
            print(line, file=sys.stderr)
        else:
            print(line)
    if not lines:
        # кадры есть (иначе pack_batch сам отказал), но `--only` не выбрал ни одного сюжета
        print("ни один сюжет не подошёл: проверьте --only", file=sys.stderr)
        return 1
    if args.dry_run:
        print(f"проба: сюжетов собрано бы {len(lines) - failed}, отказов {failed}")
    else:
        print(f"собрано {len(lines) - failed}, отказов {failed}")
    return 1 if failed else 0


def cmd_ai_path(args):
    print(load_config().wall_path.joinpath(*args.parts))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="wallgenctl", description="WallStudio: процедурные обои")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("generate", help="сгенерировать обои")
    g.add_argument("--style", default="aurora", help="стиль или all")
    g.add_argument("--seed", type=int, default=None)
    g.add_argument("--apply", action="store_true", help="сразу поставить на рабочий стол")
    g.add_argument("--sheet", default=None, help="собрать контактный лист в файл")
    g.set_defaults(func=cmd_generate)

    l = sub.add_parser("list", help="список обоев")
    l.add_argument("--kind", default="all", choices=["all", "modern", "classic", "legacy"])
    l.set_defaults(func=cmd_list)

    a = sub.add_parser("apply", help="поставить обои")
    a.add_argument("path")
    a.set_defaults(func=cmd_apply)

    t = sub.add_parser("tick", help="цикл ротации (генерация + смена)")
    t.set_defaults(func=cmd_tick)

    s = sub.add_parser("status", help="состояние")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_status)

    r = sub.add_parser("restore", help="вернуть исходный фон")
    r.set_defaults(func=cmd_restore)

    p = sub.add_parser("prune", help="почистить старые сгенерированные обои")
    p.add_argument("--keep", type=int, default=None)
    p.set_defaults(func=cmd_prune)

    sh = sub.add_parser("sheet", help="контактный лист по библиотеке")
    sh.add_argument("--out", default="/tmp/wallgen-sheet.png")
    sh.set_defaults(func=cmd_sheet)

    b = sub.add_parser("bench", help="бюджет генерации: время и RSS по стилям")
    b.set_defaults(func=cmd_bench)

    bo = sub.add_parser("_bench-one", help=argparse.SUPPRESS)
    bo.add_argument("style")
    bo.add_argument("tmp")
    bo.set_defaults(func=lambda a: (print(json.dumps(_bench_one(a.style, service.layout_for(load_config()), a.tmp))), 0)[1])

    aip = sub.add_parser("ai", help="обои из кадров внешнего чата (wallai)")
    ais = aip.add_subparsers(dest="aicmd", required=True)
    p = ais.add_parser("plan", help="prompts.jsonl → jobs.jsonl")
    p.add_argument("--from", dest="src", required=True)
    p.add_argument("--batch", required=True)
    p.add_argument("--panels", default="L,C,R")
    p.add_argument("--limit", type=int, default=None)
    p.set_defaults(func=cmd_ai_plan)
    s = ais.add_parser("status", help="сколько кадров готово")
    s.add_argument("--batch", required=True)
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_ai_status)
    k = ais.add_parser("pack", help="собрать холсты из скачанных кадров")
    k.add_argument("--batch", required=True)
    k.add_argument("--only", default=None, help="номера сюжетов через запятую: 1,9")
    k.add_argument("--dry-run", action="store_true")
    k.add_argument("--max-crop", type=float, default=None,
                   help="потолок доли кропа, % (по умолчанию ai.MAX_CROP)")
    k.set_defaults(func=cmd_ai_pack)
    d = ais.add_parser("path", help="каталог пакета для внешних скриптов")
    d.add_argument("parts", nargs="*", default=["ai"])
    d.set_defaults(func=cmd_ai_path)

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, RuntimeError) as exc:
        # отказ по геометрии и прочие ошибки пользователя: строка и код, а не трейсбек
        print(f"ошибка: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
