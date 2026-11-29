"""Восемь правок владельца от 28.11.2026 в окне: список шапки, блок «кадр», полосы.

Единственный источник правды по GUI — `tools/wallfit-desk.html`: там правки записаны
и проверены самопроверкой макета (160 checks). Здесь те же решения перенесены в
GTK-окно и проверяются по числам и пикселям, а не «на глаз»: п. 1–2 — библиотека и
режимы в списке кнопки режима, п. 3 — обрезаемое видно полупрозрачным за зелёными
рамками, п. 4 — полос прокрутки нет, п. 5–6 — листание папки с превью и нарезка в одном
блоке «кадр», п. 7 — поля `config.json` апстрима в окне нет. П. 8 считается в `deskview`
и проверяется в `tests/test_deskview.py`.

Живой фон и живой стол тесты не трогают: раскладка кладётся фикстурой.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"
SHELL = Path(__file__).resolve().parents[2] / "tools" / "wallfit-desk.html"
PHOTO_W, PHOTO_H = 2000, 1500
STAGE_W, STAGE_H = 900, 700
VEIL = (13, 15, 18)      # #0d0f12 — вуаль «это отрежется» из макета
VEIL_ALPHA = 0.55


def _gtk():
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import Gdk, GdkPixbuf, Gio, Gtk  # noqa: F401
    except Exception:
        return None
    return Gtk, Gdk, GdkPixbuf, Gio


class Base(unittest.TestCase):
    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        mods = _gtk()
        if mods is None:
            self.skipTest("нет PyGObject/Gtk 3.0")
        self.Gtk, self.Gdk, self.GdkPixbuf, self.Gio = mods
        import cairo

        from wallgen_app import deskview, gui, wallfit

        self.cairo = cairo
        self.deskview = deskview
        self.gui = gui
        self.desk = wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(self._rm)
        # однотонный кадр: по нему видно и вуаль, и окно стола на превью
        self.photo = self.dir / "красное.png"
        buf = bytes([255, 0, 0]) * (PHOTO_W * PHOTO_H)
        self._red = buf
        self.GdkPixbuf.Pixbuf.new_from_data(
            buf, self.GdkPixbuf.Colorspace.RGB, False, 8,
            PHOTO_W, PHOTO_H, 3 * PHOTO_W).savev(str(self.photo), "png", [], [])

    def _rm(self):
        import shutil

        shutil.rmtree(self.dir, ignore_errors=True)

    def make_window(self):
        type(self).seq += 1
        holder = {}
        app = self.Gtk.Application(
            application_id=f"ru.wallgen.test.edits{type(self).seq}",
            flags=self.Gio.ApplicationFlags.NON_UNIQUE,
        )

        def on_activate(active_app):
            win = self.gui.MainWindow(active_app)
            win.show_all()
            win.desk = self.desk
            holder["win"] = win
            active_app.quit()

        app.connect("activate", on_activate)
        app.run([])
        self.addCleanup(holder["win"].destroy)
        return holder["win"]

    def show_frame(self, win):
        """Как выбор фото: путь в поле «фото», кадр посеван по краям стола."""
        win.slice_entry.set_text(str(self.photo))
        win.preview = self.photo
        win.pixmap = None
        return win._source_pixbuf()

    def walk(self, widget):
        yield widget
        if isinstance(widget, self.Gtk.Container):
            for child in widget.get_children():
                yield from self.walk(child)

    def pixel(self, surface, x, y):
        buf = surface.get_data()
        i = int(y) * surface.get_stride() + int(x) * 4
        return (buf[i + 2], buf[i + 1], buf[i])

    def assertClose(self, got, want, tol=4):
        for a, b in zip(got, want):
            self.assertLessEqual(abs(a - b), tol, f"{got} не близко к {want}")


class ModeButtonList(Base):
    """П. 1–2: кнопка режима вместо «w», режимы и библиотека — в её списке."""

    def test_the_header_button_is_named_by_mode_and_accented(self):
        win = self.make_window()
        btn = win.mode_btn
        # Правка 29.11: подпись = текущий режим (стартует окно в wallfit).
        self.assertEqual(btn.get_label(), "WallFit")
        self.assertIn("suggested-action", btn.get_style_context().list_classes(),
                      "кнопка не в accent-стиле «нарезать»/«поставить»")
        bar = win.header
        # child_get_property отдаёт int, а не член enum
        self.assertEqual(bar.child_get_property(btn, "pack-type"),
                         int(self.Gtk.PackType.START))

    def test_the_modes_and_the_library_live_in_its_list(self):
        win = self.make_window()
        pop = win.mode_btn.get_popover()
        self.assertIsInstance(pop, self.Gtk.Popover)
        walked = list(self.walk(pop))
        labels = [w.get_label() for w in walked if isinstance(w, self.Gtk.RadioButton)]
        for name in ("wallfit", "wallgen", "wallai"):
            # правка 29.11 (ночь): подпись = имя режима (`WallFit`), поэтому ключ
            # сверяется без регистра
            self.assertIn(True, [name in text.lower() for text in labels],
                          f"режима {name} в списке нет: {labels}")
        for widget in (win.lib_view, win.btn_apply, win.btn_delete, win.filter_entry):
            self.assertTrue(any(w is widget for w in walked),
                            f"{type(widget).__name__} не в списке шапки")

    def test_the_rail_holds_neither_the_library_nor_its_title(self):
        """П. 1: в рельсе остаётся таблица стола, но не список обоев и не его заголовок."""
        win = self.make_window()
        walked = list(self.walk(win.rail))
        self.assertFalse(any(w is win.lib_view for w in walked),
                         "список обоев остался в рельсе")
        texts = " ".join(w.get_text() for w in walked
                         if isinstance(w, self.Gtk.Label) and w.get_text()).upper()
        self.assertNotIn("БИБЛИОТЕК", texts, f"заголовок библиотеки остался в рельсе: {texts}")

    def test_picking_a_mode_in_the_list_switches_the_page(self):
        win = self.make_window()
        for name in ("wallgen", "wallai", "wallfit"):
            win.mode_radios[name].set_active(True)
            self.assertEqual(win.pages.get_visible_child_name(), name)


class HiddenScrollbars(Base):
    """П. 4: полос прокрутки не видно — ни в рельсе, ни в списке обоев."""

    def scroll(self, widget, direction=None):
        event = self.Gdk.Event.new(self.Gdk.EventType.SCROLL)
        event.direction = direction or self.Gdk.ScrollDirection.DOWN
        seat = self.Gdk.Display.get_default().get_default_seat()
        if seat:
            event.device = seat.get_pointer()
        widget.emit("scroll-event", event)
        while self.Gtk.events_pending():
            self.Gtk.main_iteration()

    def test_every_scroller_of_the_window_hides_its_scrollbar(self):
        win = self.make_window()
        scrollers = ([w for w in self.walk(win) if isinstance(w, self.Gtk.ScrolledWindow)]
                     + [w for w in self.walk(win.mode_btn.get_popover())
                        if isinstance(w, self.Gtk.ScrolledWindow)])
        self.assertGreaterEqual(len(scrollers), 2, "проверяемых скроллеров не нашлось")
        for sw in scrollers:
            with self.subTest(child=type(sw.get_child()).__name__):
                self.assertEqual(sw.get_policy()[1], self.Gtk.PolicyType.EXTERNAL,
                                 "полоса прокрутки остаётся на экране")

    def test_the_rail_scrollbar_is_not_mapped_and_the_wheel_still_works(self):
        win = self.make_window()
        adj = win.rail_scroll.get_vadjustment()
        self.assertGreater(adj.get_upper() - adj.get_page_size(), 0,
                           "без диапазона проверка ниже пустая")
        self.assertFalse(win.rail_scroll.get_vscrollbar().get_mapped(),
                         "скроллбар рельса нарисован")
        self.scroll(win.rail_scroll)
        self.assertGreater(adj.get_value(), 0, "колесо перестало прокручивать рельс")


class FrameBlock(Base):
    """П. 5–7: превью под полями кадра; поля config.json нет.

    Вечер 28.11 (п. 2) увёл из блока «кадр» листание и нарезку — они стали декой под
    предпросмотром, поэтому здесь проверяется именно отсутствие их в рельсе.
    """

    def test_the_cut_button_is_wallslice_and_lives_on_the_deck(self):
        """Вечер 28.11 (п. 2): акцентная нарезка уехала с рельса на деку под предпросмотр.

        Название кнопки и её стиль — из макета, поэтому проверка осталась здесь, хотя
        ряд секции «кадр» её больше не содержит.
        """
        win = self.make_window()
        self.assertTrue(any(w is win.slice_run_btn for w in self.walk(win.deck)))
        self.assertFalse(any(w is win.slice_run_btn
                             for w in self.walk(win.sections["frame"])))
        self.assertEqual(win.slice_run_btn.get_label(), "WallSlice")
        self.assertIn("suggested-action",
                      win.slice_run_btn.get_style_context().list_classes())

    def test_paging_and_preview_sit_below_the_crop_fields(self):
        win = self.make_window()
        kids = win.sections["frame"].get_children()

        def row_of(widget):
            return min(i for i, box in enumerate(kids)
                       if widget in list(self.walk(box)))

        fields = row_of(win.slice_fields["mm_per_px"])
        self.assertLess(fields, row_of(win.thumb), "превью не под полями кадрирования")
        # листание и нарезка теперь под холстом, а не под полями: блок «кадр» обязан
        # остаться только полями с превью
        self.assertNotIn(win.prev_btn, list(self.walk(win.sections["frame"])))
        deck_row = win.stage_column.get_children()
        self.assertGreater(deck_row.index(win.deck), deck_row.index(win.stage))

    def test_the_preview_is_the_mockup_canvas_size(self):
        self.assertIn('<canvas id="thumb" width="160" height="90">',
                      SHELL.read_text(encoding="utf-8"))
        win = self.make_window()
        self.assertIsInstance(win.thumb, self.Gtk.DrawingArea)
        self.assertEqual(tuple(win.thumb.get_size_request()),
                         (self.deskview.THUMB_W, self.deskview.THUMB_H))
        self.assertTrue(any(w is win.thumb for w in self.walk(win.sections["frame"])))

    def test_the_upstream_config_field_is_not_on_screen(self):
        win = self.make_window()
        self.assertNotIn("config", win.slice_fields)
        texts = " ".join(w.get_text() for w in self.walk(win.rail)
                         if isinstance(w, self.Gtk.Label) and w.get_text())
        self.assertNotIn("config.json", texts)
        self.assertNotIn("апстрима", texts)

    def test_the_frame_block_is_titled_like_the_shell(self):
        html = SHELL.read_text(encoding="utf-8")
        self.assertIn("<h2>кадр</h2>", html)
        win = self.make_window()
        self.assertEqual(win.sections["frame"].get_children()[0].get_text(), "КАДР")

    def test_the_frame_recipe_keeps_working_without_the_config_field(self):
        """Поля — единственный источник рецепта: отсутствие `config` не рвёт флаги."""
        from wallgen_app import slicer

        win = self.make_window()
        self.show_frame(win)
        win.slice_fields["bezels"].set_text("DP-2=5")
        values = {key: win._field_text(w) for key, w in win.slice_fields.items()}
        opts = slicer.options(values)
        self.assertEqual(opts["bezels"], "DP-2=5")
        self.assertIn("mm_per_px", opts, "посев по краям стола не ушёл в рецепт")
        self.assertNotIn("config", opts)


class StageVeil(Base):
    """П. 3: за зелёными рамками видно обрезанное — полупрозрачным, а не пустым."""

    def paint_stage(self, win):
        surface = self.cairo.ImageSurface(self.cairo.FORMAT_ARGB32, STAGE_W, STAGE_H)
        cr = self.cairo.Context(surface)
        area = SimpleNamespace(get_allocation=lambda: SimpleNamespace(width=STAGE_W,
                                                                     height=STAGE_H))
        win._on_stage_draw(area, cr)
        surface.flush()
        return surface

    def dimmed(self, alpha, veil, base=(255, 0, 0)):
        return tuple(round(c * (1 - alpha) + v * alpha) for c, v in zip(base, veil))

    def test_the_photo_shows_dimmed_outside_the_panels(self):
        win = self.make_window()
        pixbuf = self.show_frame(win)
        surface = self.paint_stage(win)
        view = self.deskview.fit_mm(self.desk, STAGE_W, STAGE_H)
        inside = self.pixel(surface, int(view.x(315 + 598 / 2)), int(view.y(72 + 336 / 2)))
        self.assertClose(inside, (255, 0, 0), tol=2)
        spots = {"над DP-5": (view.x(100), view.y(30)),
                 "под столом": (view.x(100), view.y(self.desk.height_mm + 40))}
        want = self.dimmed(VEIL_ALPHA, VEIL)
        for label, (px, py) in spots.items():
            with self.subTest(where=label):
                self.assertClose(self.pixel(surface, int(px), int(py)), want, tol=5)

    def test_a_panel_outside_the_photo_is_hatched(self):
        """Второй конец маски: где стол выступает за кадр — полосы, а не пустота.

        Кадр 2000×1500 при 0,5 мм/px накрывает стол только до 797 мм, поэтому весь
        `HDMI-0` вне кадра; центр `DP-2` под кадром остаётся чистым красным.
        """
        win = self.make_window()
        self.show_frame(win)
        win.slice_fields["mm_per_px"].set_text("0.5")
        win.slice_fields["focus"].set_text("1,0.5")
        surface = self.paint_stage(win)
        view = self.deskview.fit_mm(self.desk, STAGE_W, STAGE_H)

        def reds(mm_x, mm_y):
            cx, cy = int(view.x(mm_x)), int(view.y(mm_y))
            return sum(1 for dx in range(-9, 10, 3) for dy in range(-9, 10, 3)
                       if self.pixel(surface, cx + dx, cy + dy)[0] > 100)

        self.assertGreaterEqual(reds(1000, 265), 12, "панель вне кадра не заштрихована")
        self.assertEqual(self.pixel(surface, int(view.x(600)), int(view.y(200))),
                         (255, 0, 0), "штриховка легла на кадр")

    def test_no_photo_means_no_veil(self):
        win = self.make_window()
        win._source_pixbuf = lambda: None
        surface = self.paint_stage(win)
        view = self.deskview.fit_mm(self.desk, STAGE_W, STAGE_H)
        self.assertClose(self.pixel(surface, int(view.x(100)), int(view.y(30))),
                         (20, 22, 26), tol=2)

    def test_the_preview_paints_the_desk_window_brighter_than_its_edges(self):
        win = self.make_window()
        pixbuf = self.show_frame(win)
        w, h = self.deskview.THUMB_W, self.deskview.THUMB_H
        surface = self.cairo.ImageSurface(self.cairo.FORMAT_ARGB32, w, h)
        cr = self.cairo.Context(surface)
        area = SimpleNamespace(get_allocation=lambda: SimpleNamespace(width=w, height=h))
        win._on_thumb_draw(area, cr)
        surface.flush()
        crop = win._frame_crop(self.desk, pixbuf)
        rect = self.deskview.thumb_rect(self.desk, crop, PHOTO_W, PHOTO_H)
        self.assertClose(self.pixel(surface, int(rect.x + rect.w / 2),
                                    int(rect.y + rect.h / 2)), (255, 0, 0), tol=2)
        # затемнение «вне окна стола» — те же #0000008c, что в `drawThumb` макета:
        # точка над окном, но внутри фото (кадр вписан в 160x90 с полями по 20 px)
        self.assertClose(self.pixel(surface, int(rect.x + rect.w / 2), 4),
                         self.dimmed(0x8C / 255.0, (0, 0, 0)), tol=6)
        # угол канвы — фон превью, а не кадр: затемнять там нечего
        corner = self.pixel(surface, 2, 2)
        self.assertLess(corner[0], corner[2], f"в углу превью вместо фона кадр: {corner}")


if __name__ == "__main__":
    unittest.main()
