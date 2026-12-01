#!/usr/bin/env python3
"""Живая приёмка 29.11.2026 (вечер): вердикт движка в окне.

Скрипт поднимает настоящее окно `wallgen-gui` и печатает по трём кадрам те числа,
которые обещает перенос из `tools/wallfit-desk.html`:

* `rc` — строка состояния (`deskview.status_text`) и её класс good/bad;
* `btn` — доступность и тултип `WallSlice`: при rc 8 кнопка выключена;
* `read` — семь строк таблицы «что видно»;
* `note` — `#saveNote` под превью;
* `red` — красное по слоям внутри маски стола: `hatch` (штриховка «вне кадра»),
  `edge` (рамка непокрытой панели), `text` (то, что ловила прежняя метрика и что
  оказалось субпиксельным контуром подписей), `outside` (всё красное вне стола —
  строка состояния, таблицы, превью) и `outside_masked` (то же, но без строк ввода
  «фото»/«папка», которые печатают путь автора и ловят красное антиалиасом —
  рецензия 8, §8.1). `changed_vs_prev` — что сдвинул тумблер
  рядом с этим рядом. Тумблер «обрезать» обязан снимать вуаль, не трогая штриховку
  и рамки.

Живой фон, живой стол и живой config.json не трогаются: кадры — свои PNG в
`tmpdir`, запуск только с песочницей `XDG_CONFIG_HOME`. Маска, размеры окна и
история ресайзов печатаются в артефакт (рецензия 29.11, круг 7, §3.3 и §5): без
них пара `rc_want` 352 / 724 невоспроизводима, а метрика красного не отделяется
от строки состояния. Каждый кадр после съёмки стирает прямоугольники полей и
полосы заметки на месте (`masked_copy(png, png, …)`) и пересчитывается по ним в
`red_published`: в пакет уходит ровно тот растр, по которому снято число
(рецензия 30.11, §4 и §10.1). Прежний `<tag>-full.png` не пишется.

`HOME` в прогоне подменять нельзя: тема окна лежит в `~/.themes`, и без неё GTK
применяет фолбэк — шапка становится на 2 px выше, стадия на 4 px ниже (замер
30.11: `crop` [404,47,714,735] против [404,49,714,731]). Что именно было подставлено,
печатается в поле `env`.

    XDG_CONFIG_HOME=/tmp/wallgen-sandbox python3 tools/measure_verdict.py --shots /tmp/verd
"""

import argparse
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cairo  # noqa: E402
import gi  # noqa: E402

gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

from wallgen_app import deskview, gui  # noqa: E402

# Три слоя стадии и то, чем они различимы на снимке. Точный цвет не сравниваем:
# и штриховка (`#ff3b30` при 0.55), и вуаль (`#0d0f12`) ложатся с альфа-каналом,
# поэтому итоговый оттенок зависит от подложки. Различимы они иначе: красный канал
# с отрывом — это штриховка и рамка непокрытой панели, а вуаль видна только как
# изменение кадра между снимками «с тумблером» и «без тумблера».
RED_MIN = 100          # нижняя граница красного для «это нарисовали мы»
RED_GAP = 40           # отрыв R от max(G, B)
# Правка 29.11 (рецензия 7, §5): одного отрыва мало — внутри маски красное ловили
# подписи панелей. Субпиксельный контур буквы даёт (203, 136, 58) и (152, 83, 29):
# R выше порога, отрыв есть, но это оранжевый, а не наш красный. Наши два цвета
# розовато-красные, то есть G и B идут рядом: рамка `#ff6b57` = (255, 107, 87),
# штриховка `#ff3b30` под 0.55 над чёрным кадром = (140, 32, 26), в антиалиасе
# (153, 70, 60) — разрыв G−B до 20. У субпиксельных полос он 54…78.
RED_RATIO = 0.55       # потолок max(G, B) / R для «это действительно красный»
RED_GB = 40            # потолок G − B: оранжевый субпиксельный контур отсекается
RED_EDGE_MIN = 240     # R рамки непокрытой панели (`#ff6b57` = 255) против штриховки (~140)


def is_red(r, g, b):
    return (r >= RED_MIN and r - max(g, b) >= RED_GAP and max(g, b) <= RED_RATIO * r
            and g - b <= RED_GB)

# (имя, ширина, высота, поля кадра) — три случая вердикта на живом столе.
CASES = (("cover", 2304, 1024, {}),
         ("small", 640, 400, {}),
         ("gap", 2304, 1024, {"mm_per_px": "0.5", "focus": "1,0.5"}))

# Запрошенный размер окна: WM отвечает своим (замер 29.11 — 1150/1080/1024 на один
# и тот же запрос), поэтому он печатается в артефакт вместе с историей ресайзов.
WIN_W, WIN_H = 1150, 940


def _record(sizes):
    def on_configure(_win, event):
        pair = [event.width, event.height]
        if not sizes or sizes[-1] != pair:
            sizes.append(pair)
        return False
    return on_configure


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
    # 900 мс, а не 300: при меньшем ожидании `import -window` успевает снять
    # недорисованную сетку (замер 28.11). Размер снимка сверяется в `row`.
    pump(900)
    subprocess.run(["import", "-window", str(win.get_window().get_xid()), str(png)],
                   check=False)
    return png


def raw(png):
    if not png.is_file():
        return None
    pix = GdkPixbuf.Pixbuf.new_from_file(str(png))
    return (pix.get_pixels(), pix.get_n_channels(), pix.get_rowstride(),
            pix.get_width(), pix.get_height())


def stage_origin(win):
    """Левый верх стадии в координатах окна — начало кадра `stage-*.png`.

    Без него маска из `stage_mask()` не переносится в обрезанный снимок, который
    лежит в пакете (целый снимок печатает домашний путь в полях «фото»/«папка»).
    """
    alloc = win.stage.get_allocation()
    if alloc.width < 2 or alloc.height < 2 or not win.stage.get_mapped():
        return (0, 0)
    return win.stage.translate_coordinates(win, 0, 0)


def stage_mask(win):
    """Стёкла панелей и контур стола в координатах окна; `None`, если стол не известен.

    Штриховка и красная рамка рисуются только по ним (`_on_stage_draw`), поэтому
    красное вне маски — это строка состояния и таблицы, а не кадр (рецензия 7, §5).
    """
    desk = win._current_desk()
    alloc = win.stage.get_allocation()
    if desk is None or alloc.width < 2 or alloc.height < 2 or not win.stage.get_mapped():
        return None
    ox, oy = stage_origin(win)
    view = deskview.fit_mm(desk, alloc.width, alloc.height)
    rects = []
    for box in deskview.panel_boxes(desk, view):
        pad = math.ceil(box.bezel) + 3          # рамка корпуса лежит снаружи стекла
        rects.append((ox + box.x - pad, oy + box.y - pad,
                      ox + box.x + box.w + pad, oy + box.y + box.h + pad))
    rects.append((ox + view.x(desk.left_mm), oy + view.y(desk.top_mm),
                  ox + view.x(desk.left_mm + desk.width_mm),
                  oy + view.y(desk.top_mm + desk.height_mm)))
    return [(int(a), int(b), int(c), int(d)) for a, b, c, d in rects]


PATH_FIELDS = ("slice_entry", "folder_entry")   # виджеты, печатающие путь к кадру
NOTE_FIELDS = ("save_note",)   # строка `#saveNote`: адрес сохранения в `~`-форме


def rects_of(win, names):
    """Прямоугольники виджетов в координатах окна — чем застирается кадр.

    Та же механика, что у `stage_mask`: аллокация виджета плюс `translate_coordinates`,
    а не константа (рецензия 8, §8.1 п. 3; полоса заметки — рецензия 30.11, §5.2:
    hardcoded RECT из `mask_note.py` пережил перенос строки и потому таял).
    Скрытый виджет — вне списка: в WallVault рельса нет, и застирать там нечего.
    """
    rects = []
    for name in names:
        widget = getattr(win, name, None)
        if widget is None:
            continue
        alloc = widget.get_allocation()
        if alloc.width < 2 or alloc.height < 2 or not widget.get_mapped():
            continue
        ox, oy = widget.translate_coordinates(win, 0, 0)
        rects.append((ox, oy, ox + alloc.width, oy + alloc.height))
    return rects


def field_rects(win):
    """Прямоугольники полей «фото»/«папка» — см. `rects_of`."""
    return rects_of(win, PATH_FIELDS)


def note_rects(win):
    """Прямоугольник строки заметки под превью — см. `rects_of`."""
    return rects_of(win, NOTE_FIELDS)


def _spans(mask, w, h):
    """Строка → непересекающиеся диапазоны колонок: иначе пересечение рамок считается дважды."""
    rows = {}
    for (x0, y0, x1, y1) in mask:
        for y in range(max(y0, 0), min(y1, h)):
            rows.setdefault(y, []).append((max(x0, 0), min(x1, w)))
    out = {}
    for y, items in rows.items():
        merged = []
        for a, b in sorted(items):
            if merged and a <= merged[-1][1]:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        out[y] = merged
    return out


def _covers(marks, cursor, x):
    """(курсор, попадает ли `x` в диапазон): диапазоны строки отсортированы, курсор идёт вперёд."""
    while cursor < len(marks) and x >= marks[cursor][1]:
        cursor += 1
    return cursor, cursor < len(marks) and marks[cursor][0] <= x < marks[cursor][1]


def red_split(png, mask=None, fields=None):
    """Красное по слоям: `hatch` и `edge` внутри маски стола, `outside` — вне её.

    Просьба рецензента 29.11 (§5) — считать отдельно штриховку, рамку панели и всё
    остальное. Разделитель по каналу R: рамка непокрытой панели — сплошной
    `#ff6b57` (R = 255), штриховка — `#ff3b30` под альфа 0.55, на чёрном пробном
    кадре её R ≈ 140. Пробные кадры нарочно чёрные: на цветном фото R штриховки
    уедет за порог, и деление станет неправдой.
    `text` — то, что брала прежняя метрика (красный канал с отрывом), но что не
    проходит строгий фильтр: субпиксельный контур подписей панелей.
    `fields` (рецензия 8, §8.1) — прямоугольники полей ввода: `outside` остаётся
    опубликованной мерой «сколько красного видит человек», а `outside_masked`
    снимает из неё красное этих полей, где счёт зависел от длины случайного имени
    temp-каталога. Без `fields` обе колонки равны.
    """
    d = raw(png)
    if d is None:
        return None
    buf, n, rs, w, h = d
    spans = _spans(mask, w, h) if mask else {}
    fspans = _spans(fields, w, h) if fields else {}
    out = {"hatch": 0, "edge": 0, "text": 0, "outside": 0, "outside_masked": 0}
    for y in range(h):
        o = y * rs
        marks = spans.get(y) or ()
        fmarks = fspans.get(y) or ()
        k = fk = 0
        for x in range(w):
            r, g, b = buf[o], buf[o + 1], buf[o + 2]
            if r >= RED_MIN and r - max(g, b) >= RED_GAP:
                k, inside = _covers(marks, k, x)
                if not inside:
                    out["outside"] += 1
                    fk, in_field = _covers(fmarks, fk, x)
                    if not in_field:
                        out["outside_masked"] += 1
                elif not is_red(r, g, b):
                    out["text"] += 1
                elif r >= RED_EDGE_MIN:
                    out["edge"] += 1
                else:
                    out["hatch"] += 1
            o += n
    return out


BAND = (0x1a, 0x1d, 0x21)     # цвет корпуса окна: полоса не похожа ни на красное, ни на текст


def masked_copy(src, dst, rects):
    """Кадр, из которого стёрты прямоугольники `rects` (src == dst — на месте).

    Нужен, чтобы кадр можно было положить в пакет наружу: поля «фото»/«папка» и
    строка заметки печатают путь (рецензия 8, §8.1 п. 4; правка 01.12 — и полоса
    `#saveNote` тоже, §5.2). Полосы берутся из той же геометрии `rects_of()`,
    что и число: кадр и метрика — из одних пикселей.
    """
    pix = GdkPixbuf.Pixbuf.new_from_file(str(src))
    surface = cairo.ImageSurface(cairo.FORMAT_RGB24, pix.get_width(), pix.get_height())
    ctx = cairo.Context(surface)
    Gdk.cairo_set_source_pixbuf(ctx, pix, 0, 0)
    ctx.paint()
    ctx.set_source_rgb(*(part / 255 for part in BAND))
    for x0, y0, x1, y1 in rects:
        ctx.rectangle(x0, y0, x1 - x0, y1 - y0)
        ctx.fill()
    surface.write_to_png(str(dst))
    return dst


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
    for key in deskview.FRAME_FIELDS:
        win.slice_fields[key].set_text("")
    win.slice_entry.set_text(deskview.display_path(str(path)))
    pump(500)
    for key, value in fields.items():
        win.slice_fields[key].set_text(value)
    pump(400)
    return path


def env_tag():
    """Среда, в которой сняты аллокации: тема окна лежит в `~/.themes`, и без живой
    `HOME` GTK применяет фолбэк — шапка растёт на 2 px, стадия худеет на 4 (замер 30.11).
    Без этого тега расхождение между двумя прогонами выглядит как правка кода.
    """
    home = os.environ.get("HOME", "")
    name = ""
    try:
        name = str(Gtk.Settings.get_default().get_property("gtk-theme-name"))
    except Exception:  # noqa: BLE001 — без графической сессии имени нет
        name = ""
    found = any((Path(home) / sub / name).is_dir()
                for sub in (".themes", ".local/share/themes")) if name else False
    return {"home": home, "gtk_theme_env": os.environ.get("GTK_THEME", ""),
            "theme_name": name, "theme_under_home": int(found)}


def row(win, shots, tag, prev=None):
    ctx = win.verdict_label.get_style_context()
    cls = "good" if ctx.has_class("good") else "bad" if ctx.has_class("bad") else ""
    png = shot(win, shots, tag) if shots else Path("")
    mask = stage_mask(win)
    fields = field_rects(win)
    strip = note_rects(win)
    red = red_split(png, mask, fields) if shots else None
    first = raw(png) if shots else None
    red_published = None
    if shots and first is not None:
        # Опубликованный кадр = измеренный: те же пиксели уходят в пакет (рецензия
        # 30.11, §4: −54/−46 px между JSON и пакетным PNG из-за закраски после съёмки).
        masked_copy(png, png, fields + strip)
        red_published = red_split(png, mask, fields)
    dims = None if first is None else [first[3], first[4]]
    stage_alloc = win.stage.get_allocation()
    rail_alloc = win.rail.get_allocation()
    rail_xy = win.rail.translate_coordinates(win, 0, 0)
    pixels = ({"changed_vs_prev": changed_px(prev, png) if prev else 0}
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
        "win": [win.get_allocated_width(), win.get_allocated_height()],
        "stage": [stage_alloc.width, stage_alloc.height],
        "shot": dims,
        "crop": [*stage_origin(win), stage_alloc.width, stage_alloc.height],
        "mask": mask,
        "fields": fields,
        "strip": strip,
        # Геометрия рельса: между днями `outside` плавает именно в нём (x < 404),
        # без этого числа расходится не метрика, а объяснение метрики.
        "rail": [rail_xy[0], rail_xy[1], rail_xy[0] + rail_alloc.width,
                 rail_xy[1] + rail_alloc.height],
        "red": red,
        "red_published": red_published,
        "live_bg": int(win.preview is None or not Path(win.preview).is_file()),
        **pixels,
    }


def run(win, shots, sizes=()):
    rows = []
    prev = None
    win.set_mode("wallfit")
    pump(600)
    prev = None
    rows.append(row(win, shots, "empty"))
    with tempfile.TemporaryDirectory() as tmp:
        for tag, w, h, fields in CASES:
            load(win, tmp, tag, w, h, fields)
            # сравнение — с предыдущим снимком, а не с самим собой (правка 29.11)
            rows.append(row(win, shots, tag, prev))
            prev = Path(shots) / f"{tag}.png" if shots else None
        # тумблер «обрезать» снимает вуаль, штриховка и рамки остаются
        win.cut_toggle.set_active(False)
        pump(600)
        rows.append(row(win, shots, "gap-nocut", prev))
        prev = Path(shots) / "gap-nocut.png" if shots else None
        win.labels_toggle.set_active(False)
        pump(600)
        rows.append(row(win, shots, "gap-nolabels", prev))
        prev = Path(shots) / "gap-nolabels.png" if shots else None
        win.cut_toggle.set_active(True)
        win.labels_toggle.set_active(True)
        pump(600)
        rows.append(row(win, shots, "gap-restored", prev))
    print(json.dumps({
        "requested": [WIN_W, WIN_H],
        "resizes": sizes,
        "env": env_tag(),
        "desk": (win.desk.width_mm if win.desk else None),
        "window": win.get_allocation().width,
        "note": ("`resizes` — история configure-event: аллокации строк зависят от неё, "
                 "без неё пара 352/724 невоспроизводима (рецензия 7, §3.3). `live_bg=1` "
                 "означает, что стадия взяла живой фон из gsettings: песочница XDG_* его "
                 "не изолирует (§3.5)."),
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
    codes = [0]

    def on_activate(a):
        win = gui.MainWindow(a)
        sizes = []
        win.connect("configure-event", _record(sizes))
        win.set_default_size(WIN_W, WIN_H)
        win.show_all()
        pump(1400)
        try:
            run(win, args.shots, sizes)
        except Exception as exc:  # noqa: BLE001
            # Прежний вариант печатал трейсбек и выходил rc 0 — пустой артефакт
            # выглядел как состоявшийся прогон.
            print(f"прибор не закончил: {exc!r}", file=sys.stderr)
            codes[0] = 1
        finally:
            a.quit()

    app.connect("activate", on_activate)
    return app.run([]) or codes[0]


if __name__ == "__main__":
    sys.exit(main())
