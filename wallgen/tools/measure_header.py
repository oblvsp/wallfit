#!/usr/bin/env python3
"""Живая приёмка 29.11.2026: шапка без дублей и подписи режимов.

Скрипт поднимает настоящее окно `wallgen-gui` и печатает по четырем режимам те
самые числа, которые правка обещает:

* `wm_title` / `wm_buttons` — что печатает наша `Gtk.HeaderBar`. В оконном режиме
  оба пусты/выключены: имя и `– ▢ ✕` несёт титлбар Muffin (`_NET_FRAME_EXTENTS`),
  и именно их дубли были видны на скриншоте;
* `mode_btn` / `deck_btn` — подпись кнопки режима (`WallFit`/`WallGen`/`WallAI`/
  `WallVault`) и акцента деки (`WallSlice`, в библиотеке — «Поставить»);
* `header_height` — сколько строк съедает шапка: её высота не должна меняться при
  переключении режимов;
* `fullscreen` — тот же замер после `fullscreen()`, где GTK титулбар не рисует, а
  значит шапка обязана вернуть и имя, и кнопки.

Запускать только с песочницей конфига; живой фон скрипт не трогает:

    XDG_CONFIG_HOME=/tmp/wallgen-sandbox python3 tools/measure_header.py --shots /tmp/hdr

Вторая партия 29.11 (ночь) добавляет к тем же строкам WallVault: скрыт ли рельс,
по центру ли окна стоят сетка ковров и дека листания, что показывает счётчик
страниц и уходит ли файл с диска по кнопке «удалить» (`stat` до и после).
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gio, Gdk, GLib, Gtk  # noqa: E402

from wallgen_app import gui, service  # noqa: E402

MODES = ("wallfit", "wallgen", "wallai", "library")


def geom(win, widget, name):
    """Центр виджета относительно центра окна: в WallVault они обязаны совпасть."""
    a = widget.get_allocation()
    return {f"{name}_alloc": [a.x, a.y, a.width, a.height],
            f"{name}_mapped": int(widget.get_mapped()),
            f"{name}_center_off": round(a.x + a.width / 2 - win.get_allocation().width / 2, 1)}


def stat_of(path):
    out = subprocess.run(["stat", "-c", "%s", str(path)],
                         capture_output=True, text=True, check=False)
    return {"rc": out.returncode, "size": out.stdout.strip()}


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end:
        Gtk.main_iteration_do(True)
    while Gtk.events_pending():
        Gtk.main_iteration_do(False)


def frame_extents(win):
    """Что WM оставил окну: в оконном режиме по верхней границе живёт его титлбар."""
    xid = win.get_window().get_xid()
    out = subprocess.run(["xprop", "-id", str(xid), "_NET_FRAME_EXTENTS"],
                         capture_output=True, text=True, check=False).stdout.strip()
    return out


def state(win):
    return bool(win.get_window().get_state() & Gdk.WindowState.FULLSCREEN)


def row(win, shots, tag):
    hb = win.header
    a = hb.get_allocation()
    r = {
        "tag": tag,
        "window_title": win.get_title(),
        "wm_title": hb.props.title,
        "wm_subtitle": hb.props.subtitle,
        "wm_buttons": hb.get_show_close_button(),
        "mode_btn": win.mode_btn.get_label(),
        "deck_btn": win.slice_run_btn.get_label(),
        "deck_mapped": int(win.deck.get_mapped()),
        "rail_mapped": int(win.rail.get_mapped()),
        "rail_visible": int(win.rail.get_visible()),
        "vault_place": win.vault_place_btn.get_label(),
        "vault_mapped": int(win.vault_deck.get_mapped()),
        "vault_count": win.vault_count.get_text(),
        "carpets": [i.title for i in win.carpets],
        "page": win.lib_page,
        "prev": int(win.vault_prev_btn.get_sensitive()),
        "next": int(win.vault_next_btn.get_sensitive()),
        **geom(win, win.vault_deck, "vault_deck"),
        **geom(win, win.lib_grid, "lib_grid"),
        "header_height": a.height,
        "header_mapped": int(hb.get_mapped()),
        "fullscreen_flag": state(win),
        "frame_extents": frame_extents(win),
    }
    if shots:
        xid = win.get_window().get_xid()
        png = Path(shots) / f"{tag}.png"
        subprocess.run(["import", "-window", str(xid), str(png)], check=False)
        r["shot"] = str(png)
    return r


def delete_probe(win, tmp):
    """«Удалить» по `stat`: файл свой, песочничный, живая библиотека не трогается."""
    from gi.repository import GdkPixbuf

    recs = {}
    for kind, answer in (("sliced", None), ("source", False), ("source", True)):
        path = Path(tmp) / f"probe-{kind}-{answer}.png"
        GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 2, 2).savev(
            str(path), "png", [], [])
        asked = []
        win._confirm_delete = lambda wall: (asked.append(wall.kind), answer)[1]
        win.select_item(service.Item(path, kind, "wall", "01-copper", 0,
                                     path.stem, 0.0, path.stat().st_size))
        pump(400)
        rec = {"before": stat_of(path), "sensitive": int(win.btn_delete.get_sensitive())}
        win._delete_selected()
        pump(400)
        rec.update(after=stat_of(path), confirm_asked=list(asked),
                   cleared=win.selected is None)
        recs[f"{kind}-{answer}"] = rec
        path.unlink(missing_ok=True)
    return recs


def run(win, shots):
    rows = []
    for mode in MODES:
        win.set_mode(mode)
        pump(900)
        rows.append(row(win, shots, f"win-{mode}"))
    win.set_mode("wallfit")
    pump(400)
    win.fullscreen()
    pump(1200)
    if not state(win):
        # Замер 28.11: в этой сессии Muffin поднимает флаг, но аллокацию не меняет.
        print("MUFFIN-NO-FULLSCREEN", file=sys.stderr)
    for mode in MODES:
        win.set_mode(mode)
        pump(900)
        rows.append(row(win, shots, f"fs-{mode}"))
    win.set_mode("library")
    pump(900)
    pages = []
    for _ in range(3):
        pages.append(row(win, shots, f"vault-p{win.lib_page + 1}"))
        win._vault_page(1)
        pump(700)
    pages.append(row(win, shots, "vault-overflow"))
    with tempfile.TemporaryDirectory() as tmp:
        deleted = delete_probe(win, tmp)
    print(json.dumps({"app_name": gui.APP_NAME, "rows": rows, "pages": pages,
                      "delete": deleted}, ensure_ascii=False, indent=1))
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--shots", default="", help="папка для PNG-снимков")
    args = ap.parse_args()
    if args.shots:
        Path(args.shots).mkdir(parents=True, exist_ok=True)
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("нет графической сессии", file=sys.stderr)
        return 2

    app = Gtk.Application(application_id="ru.wallgen.measure.header",
                          flags=Gio.ApplicationFlags.NON_UNIQUE)

    def on_activate(a):
        win = gui.MainWindow(a)
        win.set_default_size(1150, 940)
        win.show_all()
        pump(1200)
        try:
            run(win, args.shots)
        finally:
            a.quit()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    sys.exit(main())
