#!/usr/bin/env python3
"""Живая приёмка раскладки 28.11.2026 (вечер): fullscreen на центральном мониторе.

Скрипт поднимает настоящее окно `wallgen-gui`, разворачивает его на весь экран и
печатает аллокации рельса, стадии и деки в каждом из четырёх режимов. Числа идут в
`docs/readme/budget-and-acceptance.md`, поэтому здесь нет ни подставных размеров, ни «проверено
глазами»:

* `delta_vs_first` — разница аллокаций с первым режимом; обязана быть нулями, иначе
  рельс снова скачет при переключении (утренняя жалоба владельца);
* `deck_minus_axis` — центр деки минус ось стола: п. 1–2 («дека под серединой
  центрального монитора»);
* `root_margins`/`cm_px` — поля в 1 физический см.

Запускать только с песочницей конфига:

    XDG_CONFIG_HOME=/tmp/wallgen-sandbox python3 tools/measure_layout.py --shots /tmp/shots

Снимки делаются `import` по X-id окна: `Gdk.pixbuf_get_from_window` в этой сборке нет.
"""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gio, Gdk, GLib, Gtk  # noqa: E402

from wallgen_app import deskview, gui  # noqa: E402

MODES = ("wallfit", "wallgen", "wallai", "library")


def rect(w):
    a = w.get_allocation()
    return [a.x, a.y, a.width, a.height]


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end:
        Gtk.main_iteration_do(True)
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)


def measure(win, shots, tag):
    """Одна строка отчёта: аллокации плюс три числа, на которые смотрит приёмка."""
    stage = rect(win.stage)
    deck = rect(win.deck)
    rail = rect(win.rail)
    axis = None
    if win.desk is not None:
        axis = deskview.deck_axis_x(win._stage_box()[0], win._stage_box()[1], win.desk)
    deck_cx = deck[0] + deck[2] / 2.0
    row = {
        "mode": tag,
        "stage": stage,
        "stage_box": list(win._stage_box()),
        "axis_x": None if axis is None else round(stage[0] + axis, 1),
        "rail": rail,
        "rail_request": list(win.rail.get_size_request()),
        "deck": deck,
        "deck_center": round(deck_cx, 1),
        "deck_minus_axis": None if axis is None else round(deck_cx - (stage[0] + axis), 1),
        "deck_margins": [int(win.deck.get_margin_start()), int(win.deck.get_margin_end())],
        "root_margins": [int(win.root.get_margin_start()), int(win.root.get_margin_end())],
        "root_spacing": int(win.root.get_spacing()),
        "cm_px": win.cm_px(),
    }
    if shots:
        xid = win.get_window().get_xid()
        out = Path(shots) / f"{tag}.png"
        subprocess.run(["import", "-window", str(xid), str(out)], check=False)
        row["shot"] = str(out)
    return row


def run(win, shots):
    rows = []
    for mode in MODES:
        win.set_mode(mode)
        # 300 мс на смене режима хватало, пока не появилась сетка ковров: превью
        # грузятся асинхронно, и `import` успевал снять окно между «всё стёрто» и
        # дорисовкой — на `DP-2` это дало полностью пустой PNG при верных аллокациях.
        pump(900)
        rows.append(measure(win, shots, mode))
    base = rows[0]
    for row in rows[1:]:
        row["delta_vs_first"] = {
            key: [a - b for a, b in zip(row[key], base[key])] for key in ("rail", "stage", "deck")
        }
    print(json.dumps({"window": rect(win), "monitor": monitor_of(win), "rows": rows},
                     ensure_ascii=False, indent=1))
    return rows


def monitors():
    """(индекс, имя, геометрия) живого стола по GDK — окно ставится на выбранный."""
    display = Gdk.Display.get_default()
    out = []
    for i in range(display.get_n_monitors()):
        mon = display.get_monitor(i)
        g = mon.get_geometry()
        out.append((i, mon.get_model(), [g.x, g.y, g.width, g.height]))
    return out


def monitor_of(win):
    for i, name, geo in monitors():
        if geo[2] == win.get_allocation().width:
            return {"index": i, "name": name, "geometry": geo}
    return {"index": None, "name": None, "geometry": None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="", help="папка для PNG-снимков режима")
    ap.add_argument("--monitor", default="",
                    help="ширина монитора, на который разворачивать окно (по умолчанию — первый)")
    args = ap.parse_args()
    if args.shots:
        Path(args.shots).mkdir(parents=True, exist_ok=True)
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("нет графической сессии", file=sys.stderr)
        return 2
    print(json.dumps({"monitors": monitors()}, ensure_ascii=False), file=sys.stderr)

    app = Gtk.Application(application_id="ru.wallgen.measure.layout",
                          flags=Gio.ApplicationFlags.NON_UNIQUE)

    def on_activate(a):
        win = gui.MainWindow(a)
        idx = 0
        for i, _name, geo in monitors():
            if args.monitor and geo[2] == int(args.monitor):
                idx = i
        # В этой сборке PyGObject метод унаследован отdeprecated-варианта:
        # `fullscreen_on_monitor(screen: Gdk.Screen, monitor: int)`, а не (display, monitor).
        screen = Gdk.Screen.get_default()
        win.fullscreen_on_monitor(screen, idx)
        win.show_all()
        pump(1200)
        try:
            run(win, args.shots)
        finally:
            # Без `quit` в `finally` исключение из замера оставляет GTK крутить цикл,
            # и процесс висит до внешнего таймаута вместо того, чтобы показать трейсбек.
            a.quit()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    sys.exit(main())
