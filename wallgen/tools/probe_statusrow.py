#!/usr/bin/env python3
"""Аллокации ряда `#status` при разных ширинах окна, без WM-истории.

Вопрос рецензента 7 (§3.3) закрыт только наполовину: `resize(1150)` под нагрузкой
гейта не дождался ширины (окно осталось 960x800 — дефолт GTK без запроса), и
проверка упала. Здесь замеряется то же самое на трёх способах задать размер:
`resize()`, `set_size_request()`, `set_geometry_hints()` — и печатается, какой из
них даёт детерминированную ширину.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import gui  # noqa: E402  (он делает require_version("Gtk", "3.0"))

from gi.repository import GdkPixbuf, Gio, Gtk  # noqa: E402  (после gui, иначе Gtk поднимется 4-м)


def pump(ms):
    end = time.time() + ms / 1000
    while time.time() < end:
        while Gtk.events_pending():
            Gtk.main_iteration_do(False)
        time.sleep(0.002)


def widths(label):
    return label.get_preferred_width()[1], label.get_allocated_width()


def load_frame(win):
    """Чёрный кадр 2304x1024 и поля, дающие отказ rc 8 — как в тесте."""
    import tempfile
    from pathlib import Path

    from wallgen_app import deskview
    tmp = tempfile.mkdtemp()
    p = Path(tmp) / "gap.png"
    GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 2304, 1024).savev(
        str(p), "png", [], [])
    for key in deskview.FRAME_FIELDS:
        win.slice_fields[key].set_text("")
    win.slice_entry.set_text(str(p))
    pump(500)
    win.slice_fields["mm_per_px"].set_text("0.5")
    win.slice_fields["focus"].set_text("1,0.5")
    pump(400)
    return p


def measure(win, how, w, h):
    from gi.repository import Gdk
    if how == "resize":
        win.resize(w, h)
    elif how == "request":
        win.set_size_request(w, h)
        win.resize(w, h)
    elif how == "hints":
        geom = Gdk.Geometry()
        geom.min_width = geom.max_width = w
        geom.min_height = geom.max_height = h
        win.set_geometry_hints(None, geom,
                               Gdk.WindowHints.MIN_SIZE | Gdk.WindowHints.MAX_SIZE)
        win.resize(w, h)
    for _ in range(25):
        pump(200)
        if win.get_allocated_width() == w:
            break
    rc_want, rc_alloc = widths(win.verdict_label)
    ds_want, ds_alloc = widths(win.dsize_label)
    print(f"{how:8s} запрошено {w}x{h}: окно {win.get_allocated_width()}x"
          f"{win.get_allocated_height()} · rc natural/alloc {rc_want}/{rc_alloc} · "
          f"dsize {ds_want}/{ds_alloc} · ratio {rc_alloc / max(ds_alloc, 1):.2f}")
    if how == "hints":
        win.set_geometry_hints(None, None, Gdk.WindowHints(0))
        win.set_size_request(-1, -1)
    return win.get_allocated_width() == w


def main():
    app = Gtk.Application(application_id="ru.wallgen.probe.statusrow",
                          flags=Gio.ApplicationFlags.NON_UNIQUE)
    ok = []

    def on_activate(a):
        try:
            win = gui.MainWindow(a)
            win.show_all()
            pump(1200)
            win.set_mode("wallfit")
            pump(600)
            load_frame(win)
            print(f"вердикт: {win.verdict_label.get_text()!r}")
            for w in (700, 960, 1150, 1400):
                ok.append(measure(win, "resize", w, 940))
        finally:
            a.quit()

    app.connect("activate", on_activate)
    rc = app.run([])
    print("детерминировано способов:", sum(ok), "из", len(ok))
    return rc


if __name__ == "__main__":
    sys.exit(main())
