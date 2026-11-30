#!/usr/bin/env python3
"""Печатает аллокации соседей стадии — прибор для вопроса «почему кадр сместился на 2 px».

Прогон только с песочницей `XDG_*`; живой стол и фон не трогаются. Корень пакета берётся
из аргумента, чтобы сравнить рабочее дерево с HEAD (A/B по `gui.py`).

`HOME` в прогоне подменять нельзя: имя темы GTK получает из GSettings через dconf сессии,
а CSS темы ищется по `$HOME/.themes` — без живого `HOME` применяется фолбэк, и ряды растут
на 2 px (замер 30.11: шапка 47/стадия 735 против 49/731 при одном и том же окне 1150×940).
Что именно было в среде, печатается в поле `settings`.
"""

import json
import os
import sys
import time
from pathlib import Path

root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]).resolve()
sys.path.insert(0, str(root))

import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk  # noqa: E402

from wallgen_app import gui  # noqa: E402


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end:
        if Gtk.events_pending():
            Gtk.main_iteration_do(False)
        else:
            time.sleep(0.002)


def alloc(win, name):
    w = getattr(win, name, None)
    if w is None:
        return None
    a = w.get_allocation()
    try:
        x, y = w.translate_coordinates(win, 0, 0)
    except Exception:  # noqa: BLE001
        x = y = -1
    return {"alloc": [x, y, a.width, a.height],
            "mapped": bool(w.get_mapped()),
            "visible": bool(w.get_visible()),
            "want_w": w.get_preferred_width()[1],
            "want_h": w.get_preferred_height()[1]}


def main():
    if not os.environ.get("XDG_CONFIG_HOME", "").startswith("/tmp/"):
        print("нужна песочница XDG_CONFIG_HOME в /tmp", file=sys.stderr)
        return 2
    app = Gtk.Application(application_id="ru.wallgen.geo.probe",
                          flags=Gio.ApplicationFlags.NON_UNIQUE)

    def on_activate(a):
        win = gui.MainWindow(a)
        win.set_default_size(1150, 940)
        win.show_all()
        pump(1400)
        if "--fs" in sys.argv[2:]:
            win.fullscreen()
            pump(700)
        win.set_mode("wallfit")
        pump(600)
        settings = Gtk.Settings.get_default()
        theme = str(settings.get_property("gtk-theme-name"))
        out = {
            "root": str(root),
            "settings": {
                "theme": theme,
                "icons": str(settings.get_property("gtk-icon-theme-name")),
                "font": str(settings.get_property("gtk-font-name")),
                "deco": str(settings.get_property("gtk-decoration-layout")),
                "env_theme": os.environ.get("GTK_THEME", ""),
                "home": os.environ.get("HOME", ""),
                "theme_resolved": int(any(
                    (Path(os.environ.get("HOME", "")) / sub / theme).is_dir()
                    for sub in (".themes", ".local/share/themes"))),
            },
            "win": [win.get_allocated_width(), win.get_allocated_height()],
            "fullscreen": bool(win._fullscreen),
            "status_text": win.status_label.get_text(),
            "rc_text": win.verdict_label.get_text(),
            "header": alloc(win, "header"),
            "root_box": alloc(win, "root"),
            "stage": alloc(win, "stage"),
            "stage_column": alloc(win, "stage_column"),
            "status_strip": alloc(win, "status_strip"),
            "deck": alloc(win, "deck"),
            "vault_deck": alloc(win, "vault_deck"),
            "lib_grid": alloc(win, "lib_grid"),
        }
        print(json.dumps(out, ensure_ascii=False, indent=1))
        a.quit()
        return 0

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    sys.exit(main())
