"""Командный интерфейс WallGen."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import desktop, service
from .engine import STYLES, Layout, contact_sheet
from .settings import ALL_STYLES, load_config, save_config


def _print(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def cmd_generate(args):
    cfg = load_config()
    styles = list(ALL_STYLES) if args.style == "all" else [args.style]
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
    sch = st["schedule"]
    print(f"расписание: {sch['state']} / {sch['unit']} (следующий запуск: {sch['next_run'] or '—'})")
    if st["legacy_active"]:
        print("старые таймеры ещё активны:", ", ".join(st["legacy_active"]))
    print("последние показы:")
    for h in st["history"][-5:]:
        print("  ", time.strftime("%Y-%m-%d %H:%M", time.localtime(h.get("ts", 0))), h.get("file"))
    return 0


def cmd_schedule(args):
    cfg = load_config()
    if args.action == "enable":
        cfg.schedule_enabled = True
        save_config(cfg)
        desktop.ensure_launchers()
        _print(desktop.enable_schedule(cfg.interval_minutes))
    elif args.action == "disable":
        cfg.schedule_enabled = False
        save_config(cfg)
        _print(desktop.disable_schedule())
    elif args.action == "set":
        cfg.interval_minutes = max(5, args.interval)
        save_config(cfg)
        if cfg.schedule_enabled:
            desktop.ensure_launchers()
            _print(desktop.enable_schedule(cfg.interval_minutes))
        else:
            desktop.write_units(cfg.interval_minutes)
            _print(desktop.schedule_status())
    else:
        _print(desktop.schedule_status())
    return 0


def cmd_restore(args):
    uri = service.restore_original()
    print("восстановлено:", uri)
    return 0


def cmd_migrate(args):
    moved = desktop.migrate_legacy()
    print("отключено и убрано:", ", ".join(moved) if moved else "ничего")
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


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="wallgenctl", description="WallGen: процедурные обои")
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

    sc = sub.add_parser("schedule", help="расписание systemd")
    sc.add_argument("action", nargs="?", default="status", choices=["status", "enable", "disable", "set"])
    sc.add_argument("--interval", type=int, default=360, help="минут между сменами")
    sc.set_defaults(func=cmd_schedule)

    r = sub.add_parser("restore", help="вернуть исходный фон")
    r.set_defaults(func=cmd_restore)

    m = sub.add_parser("migrate-legacy", help="отключить старые таймеры wallgen-rotate/verify")
    m.set_defaults(func=cmd_migrate)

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

    args = ap.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, RuntimeError) as exc:
        # отказ по геометрии и прочие ошибки пользователя: строка и код, а не трейсбек
        print(f"ошибка: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
