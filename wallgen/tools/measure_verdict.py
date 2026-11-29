#!/usr/bin/env python3
"""Живая приёмка 29.11.2026 (вечер): вердикт движка в окне.

Скрипт поднимает настоящее окно `wallgen-gui` и печатает по трём кадрам те числа,
которые обещает перенос из `tools/wallfit-desk.html`:

* `rc` — строка состояния (`deskview.status_text`) и её класс good/bad;
* `btn` — доступность и тултип `WallSlice`: при rc 8 кнопка выключена;
* `read` — семь строк таблицы «что видно»;
* `note` — `#saveNote` под превью;
* `red_px` — сколько пикселей снимка красные: штриховка «стол вне кадра» и рамка
  непокрытой панели; `changed_vs_prev` — что сдвинул тумблер рядом с этим рядом.
  Тумблер «обрезать» обязан снимать вуаль, не трогая штриховку и рамки.

Живой фон, живой стол и живой config.json не трогаются: кадры — свои PNG в
`tmpdir`, запуск только с песочницей `XDG_CONFIG_HOME`.

    XDG_CONFIG_HOME=/tmp/wallgen-sandbox python3 tools/measure_verdict.py --shots /tmp/verd
"""

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import gi  # noqa: E402

gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from wallgen_app import gui  # noqa: E402

# Три слоя стадии и то, чем они различимы на снимке. Точный цвет не сравниваем:
# и штриховка (`#ff3b30` при 0.55), и вуаль (`#0d0f12`) ложатся с альфа-каналом,
# поэтому итоговый оттенок зависит от подложки. Различимы они иначе: красный канал
# с отрывом — это штриховка и рамка непокрытой панели, а вуаль видна только как
# изменение кадра между снимками «с тумблером» и «без тумблера».
RED_MIN = 100          # нижняя граница красного для «это нарисовали мы»
RED_GAP = 40           # отрыв R от max(G, B)

# (имя, ширина, высота, поля кадра) — три случая вердикта на живом столе.
CASES = (("cover", 2304, 1024, {}),
         ("small", 640, 400, {}),
         ("gap", 2304, 1024, {"mm_per_px": "0.5", "focus": "1,0.5"}))


def pump(ms):
    end = GLib.get_monotonic_time() + ms * 1000
    while GLib.get_monotonic_time() < end:
        if Gtk.events_pending():
            Gtk.main_iteration_do(False)
        else:
            time.sleep(0.002)


def widths(label):
    """(нужная ширина, полученная): многоточие там, где нужная больше полученной.

    `Pango.LayoutLine` в этом билде не отдаёт напечатанный текст, а natural width
    эллипсируемого ярлыка = ширина полного текста — этого хватает для замера.
    """
    return label.get_preferred_width()[1], label.get_allocated_width()


def shot(win, shots, tag):
    png = Path(shots) / f"{tag}.png"
    subprocess.run(["import", "-window", str(win.get_window().get_xid()), str(png)],
                   check=False)
    return png


def raw(png):
    if not png.is_file():
        return None
    pix = GdkPixbuf.Pixbuf.new_from_file(str(png))
    return (pix.get_pixels(), pix.get_n_channels(), pix.get_rowstride(),
            pix.get_width(), pix.get_height())


def red_px(png):
    """Сколько пикселей снимка красные: штриховка «стол вне кадра» плюс рамка."""
    d = raw(png)
    if d is None:
        return -1
    buf, n, rs, w, h = d
    out = 0
    for y in range(h):
        o = y * rs
        for _ in range(w):
            if buf[o] >= RED_MIN and buf[o] - max(buf[o + 1], buf[o + 2]) >= RED_GAP:
                out += 1
            o += n
    return out


def changed_px(a, b):
    """Сколько пикселей изменилось между двумя снимками — эффект тумблера."""
    da, db = raw(a), raw(b)
    if not da or not db or da[3:] != db[3:]:
        return -1
    buf_a, buf_b, n, rs, w, h = da[0], db[0], da[1], da[2], da[3], da[4]
    out = 0
    for y in range(h):
        base = y * rs
        for x in range(w):
            o = base + x * n
            if buf_a[o] != buf_b[o] or buf_a[o + 1] != buf_b[o + 1] \
                    or buf_a[o + 2] != buf_b[o + 2]:
                out += 1
    return out


def load(win, tmp, tag, w, h, fields):
    path = Path(tmp) / f"{tag}.png"
    GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, w, h).savev(
        str(path), "png", [], [])
    win.slice_fields["mm_per_px"].set_text("")
    win.slice_fields["shift"].set_text("")
    win.slice_entry.set_text(str(path))
    pump(500)
    for key, value in fields.items():
        win.slice_fields[key].set_text(value)
    pump(400)
    return path


def row(win, shots, tag, prev=None):
    ctx = win.verdict_label.get_style_context()
    cls = "good" if ctx.has_class("good") else "bad" if ctx.has_class("bad") else ""
    png = shot(win, shots, tag) if shots else Path("")
    pixels = ({"red_px": red_px(png),
               "changed_vs_prev": changed_px(prev, png) if prev else 0}
              if shots else {})
    rc_want, rc_alloc = widths(win.verdict_label)
    st_want, st_alloc = widths(win.status_label)
    return {
        "tag": tag,
        "rc": win.verdict_label.get_text(),
        "rc_want": rc_want,
        "rc_alloc": rc_alloc,
        "rc_cut": int(rc_want > rc_alloc),
        "status_want": st_want,
        "status_alloc": st_alloc,
        "status_cut": int(st_want > st_alloc),
        "cls": cls,
        "dsize": win.dsize_label.get_text(),
        "btn": int(win.slice_run_btn.get_sensitive()),
        "tip": win.slice_run_btn.get_tooltip_text(),
        "note": win.save_note.get_text(),
        "read": win.read_rows(),
        "cut_on": int(win.cut_toggle.get_active()),
        "labels_on": int(win.labels_toggle.get_active()),
        **({f"px_{k}": v for k, v in pixels.items()} if pixels else {}),
    }


def run(win, shots):
    rows = []
    prev = None
    win.set_mode("wallfit")
    pump(600)
    prev = Path(shots) / "empty.png" if shots else None
    rows.append(row(win, shots, "empty"))
    with tempfile.TemporaryDirectory() as tmp:
        for tag, w, h, fields in CASES:
            load(win, tmp, tag, w, h, fields)
            prev = Path(shots) / f"{tag}.png" if shots else None
            rows.append(row(win, shots, tag, prev))
        # тумблер «обрезать» снимает вуаль, штриховка и рамки остаются
        win.cut_toggle.set_active(False)
        pump(600)
        png = Path(shots) / "gap-nocut.png" if shots else None
        rows.append(row(win, shots, "gap-nocut", prev))
        prev = png
        win.labels_toggle.set_active(False)
        pump(600)
        png = Path(shots) / "gap-nolabels.png" if shots else None
        rows.append(row(win, shots, "gap-nolabels", prev))
        prev = png
        win.cut_toggle.set_active(True)
        win.labels_toggle.set_active(True)
        pump(600)
        rows.append(row(win, shots, "gap-restored", prev))
    print(json.dumps({"desk": (win.desk.width_mm if win.desk else None),
                      "window": win.get_allocation().width,
                      "rows": rows}, ensure_ascii=False, indent=1))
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
    cfg = Path(os.environ.get("XDG_CONFIG_HOME", "") or (Path.home() / ".config"))
    if cfg == Path.home() / ".config":
        print("нужна песочница XDG_CONFIG_HOME, живая конфигурация не трогается",
              file=sys.stderr)
        return 2

    app = Gtk.Application(application_id="ru.wallgen.measure.verdict",
                          flags=Gio.ApplicationFlags.NON_UNIQUE)

    def on_activate(a):
        win = gui.MainWindow(a)
        win.set_default_size(1150, 940)
        win.show_all()
        pump(1400)
        try:
            run(win, args.shots)
        finally:
            a.quit()

    app.connect("activate", on_activate)
    return app.run([])


if __name__ == "__main__":
    sys.exit(main())
