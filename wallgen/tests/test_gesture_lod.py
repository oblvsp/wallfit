"""Жест рисует быстро, покой рисует правильно: LOD-копия, FAST и молчащее превью.

Замер 31.12.2026 на DeskMin (стадия 700x500, превью 320x240, 7 повторов, медиана):
одно событие панорамирования стоит 24,02 мс на источнике 1280x1024, 88,71 мс на 4K и
215,41 мс на 6000x4000 — то есть 41/11/4,6 кадра в секунду. Из них 97,4…99,8 % —
блит, и каждое событие платит ДВУМЯ блитами, потому что `_repaint` безусловно
дергает превью. Вариант D+B+A даёт 2,08/4,40/4,38 мс.

Отсюда три правила, которые тут проверяются, и одно ограничение: ускорение живёт
только внутри жеста. Как только пользователь отпустил кнопку или колесо замолчало,
стадия обязана вернуться на полный источник и GOOD-фильтр — иначе окно начнёт
показывать мыло вместо картинки, и это уже не оптимизация, а подмена результата.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wallgen_app import deskview, gui, wallfit  # noqa: E402  # сначала gui: require_version
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk  # noqa: E402

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"
# Заведомо больше LOD-копии: иначе нечем проверить, что стадия берёт именно её.
PHOTO_W, PHOTO_H = 4024, 1920


class GestureLodTest(unittest.TestCase):
    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        self.desk = wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(self._rm)
        self.photo = self.dir / "кадр.png"
        GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, PHOTO_W, PHOTO_H) \
            .savev(str(self.photo), "png", [], [])
        self.small = self.dir / "мелкий.png"
        GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 640, 400) \
            .savev(str(self.small), "png", [], [])
        self.other = self.dir / "готовые-обои.png"
        GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 5000, 3000) \
            .savev(str(self.other), "png", [], [])

    def _rm(self):
        import shutil

        shutil.rmtree(self.dir, ignore_errors=True)

    def make_window(self):
        type(self).seq += 1
        holder = {}
        app = Gtk.Application(
            application_id=f"ru.wallgen.test.gesture{type(self).seq}",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )

        def on_activate(active_app):
            win = gui.MainWindow(active_app)
            win.show_all()
            win.desk = self.desk          # живой стол тесту не нужен
            holder["win"] = win
            active_app.quit()

        app.connect("activate", on_activate)
        app.run([])
        self.addCleanup(holder["win"].destroy)
        return holder["win"]

    def show_frame(self, win, path=None):
        """Как после выбора фото: путь в поле «фото», картинка на стадии."""
        path = path or self.photo
        win.slice_entry.set_text(str(path))
        win.preview = Path(path)
        win.pixmap = None
        return win._source_pixbuf()

    # ------------------------------------------------------------------ события

    def press(self, win, x=300, y=200):
        event = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
        event.x, event.y, event.button = x, y, 1
        event.state = Gdk.ModifierType.BUTTON1_MASK
        win.stage.emit("button-press-event", event)

    def move(self, win, x=340, y=230, button_held=True):
        event = Gdk.Event.new(Gdk.EventType.MOTION_NOTIFY)
        event.x, event.y = x, y
        event.state = Gdk.ModifierType.BUTTON1_MASK if button_held \
            else Gdk.ModifierType(0)
        win.stage.emit("motion-notify-event", event)

    def release(self, win, x=340, y=230):
        event = Gdk.Event.new(Gdk.EventType.BUTTON_RELEASE)
        event.x, event.y, event.button = x, y, 1
        win.stage.emit("button-release-event", event)

    def wheel(self, win, x=300, y=200, direction=Gdk.ScrollDirection.UP):
        event = Gdk.Event.new(Gdk.EventType.SCROLL)
        event.x, event.y = x, y
        event.direction = direction
        win.stage.emit("scroll-event", event)

    def pump(self, ms=400):
        loop = GLib.MainLoop()
        GLib.timeout_add(ms, loop.quit)
        loop.run()

    def counts(self, win):
        """Сколько раз за прогон перерисовываются стадия и превью."""
        seen = {"stage": 0, "thumb": 0}

        def bump(key):
            seen[key] += 1

        win.stage.queue_draw = lambda: bump("stage")
        win.thumb.queue_draw = lambda: bump("thumb")
        return seen

    def blits(self, win):
        """Размеры источника, которые стадия реально кладёт на канву."""
        seen = []
        real = win._blit

        def spy(cr, pixbuf, target, src, filt=None):
            seen.append((pixbuf.get_width(), pixbuf.get_height()))
            return real(cr, pixbuf, target, src, filt)

        win._blit = spy
        return seen

    def laid(self):
        """Что реально легло на канву: (паттерн, pixbuf) в момент укладки.

        Смотреть `cr.get_source()` после блита нельзя: он работает внутри
        `save()/restore()`, и restore возвращает контексту прежний источник.
        Поэтому подглядываем в сам объект паттерна в момент укладки.
        """
        seen = []
        real = gui.Gdk

        class Shim:
            def cairo_set_source_pixbuf(_self, cr, pb, x, y):
                real.cairo_set_source_pixbuf(cr, pb, x, y)
                seen.append((cr.get_source(), pb))

            def __getattr__(_self, name):
                return getattr(real, name)

        gui.Gdk = Shim()
        self.addCleanup(setattr, gui, "Gdk", real)
        return seen

    def paint_stage(self, win, width=700, height=500):
        import cairo

        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
        cr = cairo.Context(surface)
        area = SimpleNamespace(get_allocation=lambda: SimpleNamespace(
            width=width, height=height))
        win._on_stage_draw(area, cr)
        surface.flush()
        return cr

    # ------------------------------------------------- B: превью молчит на жесту

    def test_a_drag_holds_the_thumb_back(self):
        """Превью 320x240 платит 9…88 мс за каждый кадр тяги и на жесте не читается."""
        win = self.make_window()
        self.show_frame(win)
        seen = self.counts(win)
        self.press(win)
        self.move(win)
        self.assertTrue(win._gesture, "тяга не объявлена жестом — превью продолжит краситься")
        self.assertGreater(seen["stage"], 0, "стадия на тяге не перерисовалась")
        self.assertEqual(seen["thumb"], 0, "превью рисуется на каждом кадре тяги")

    def test_the_rest_repaint_still_paints_the_thumb(self):
        """Вне жеста превью рисуется как раньше: экономия не имеет права его съесть."""
        win = self.make_window()
        self.show_frame(win)
        seen = self.counts(win)
        win._repaint()
        self.assertEqual(seen["stage"], 1)
        self.assertEqual(seen["thumb"], 1)

    def test_the_gesture_never_starts_without_a_drag(self):
        """Готовые обои не кроются: на них тяга отказывает и ускорять нечего."""
        win = self.make_window()
        self.show_frame(win)
        win.preview = self.other
        seen = self.counts(win)
        self.press(win)
        self.move(win)
        self.assertFalse(win._gesture)
        win._repaint()
        self.assertEqual(seen["thumb"], 1, "на отказе жеста превью обязано остаться")

    def test_losing_the_button_ends_the_gesture(self):
        """Маска кнопки слетела (алт-таб, перехват) — окно не должно залипнуть в FAST."""
        win = self.make_window()
        self.show_frame(win)
        self.press(win)
        self.move(win)
        self.assertTrue(win._gesture)
        self.move(win, button_held=False)
        self.assertFalse(win._gesture, "жест пережил отпущенную кнопку")

    def test_release_returns_the_window_to_the_quality_picture(self):
        win = self.make_window()
        self.show_frame(win)
        self.press(win)
        self.move(win)
        seen = self.counts(win)
        self.release(win)
        self.assertFalse(win._gesture)
        self.assertEqual(seen["thumb"], 1, "после тяги превью не перерисовали")

    def test_the_wheel_ends_its_own_gesture(self):
        """У колеса нет release: тишина в 120 мс и есть конец жеста."""
        win = self.make_window()
        self.show_frame(win)
        self.wheel(win)
        self.assertTrue(win._gesture)
        self.pump(400)
        self.assertFalse(win._gesture, "жест колеса не погас сам")
        seen = self.counts(win)
        win._repaint()
        self.assertEqual(seen["thumb"], 1)

    # ------------------------------------------------------- A: фильтр на жесту

    def test_the_blit_filter_is_fast_only_while_dragging(self):
        import cairo

        win = self.make_window()
        pixbuf = self.show_frame(win)
        target = deskview.Rect(0, 0, 700, 500)
        src = (0, 0, pixbuf.get_width(), pixbuf.get_height())
        cr = self.paint_stage(win)
        laid = self.laid()
        win._blit(cr, pixbuf, target, src, win._blit_filter())
        self.assertEqual(laid[-1][0].get_filter(), cairo.FILTER_GOOD,
                         "в покое источник обязан фильтроваться GOOD")
        win._gesture = True
        win._blit(cr, pixbuf, target, src, win._blit_filter())
        self.assertEqual(laid[-1][0].get_filter(), cairo.FILTER_FAST,
                         "на жесте фильтр не FAST — замер не выполняется")

    def test_the_stage_paints_fast_only_while_dragging(self):
        import cairo

        win = self.make_window()
        self.show_frame(win)
        laid = self.laid()
        self.paint_stage(win)
        self.assertEqual({pat.get_filter() for pat, _ in laid}, {cairo.FILTER_GOOD},
                         "в покое стадия кладёт источник не GOOD-фильтром")
        del laid[:]
        win._gesture = True
        self.paint_stage(win)
        self.assertEqual({pat.get_filter() for pat, _ in laid}, {cairo.FILTER_FAST},
                         "на жесте стадия кладёт источник не FAST-фильтром")

    def test_an_exposed_thumb_on_the_gesture_is_cheap_too(self):
        """Превью рисует не только `_repaint`: expose от чужого окна платит полным кадром.

        Замер 31.12: случайный кадр превью на жесте — 87,63 мс из 93,14 мс всего
        события, поэтому и он обязан брать копию, а геометрия окна стола — оставаться
        по полному полотну.
        """
        import cairo

        win = self.make_window()
        pixbuf = self.show_frame(win)
        lod = win._lod_pixbuf()
        laid = self.laid()
        area = SimpleNamespace(get_allocation=lambda: SimpleNamespace(
            width=320, height=240))
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 240)
        cr = cairo.Context(surface)
        win._on_thumb_draw(area, cr)
        self.assertEqual({pb.get_width() for _, pb in laid}, {pixbuf.get_width()},
                         "в покое превью рисует не полное полотно")
        self.assertEqual({pat.get_filter() for pat, _ in laid}, {cairo.FILTER_GOOD})
        del laid[:]
        win._gesture = True
        win._on_thumb_draw(area, cr)
        self.assertEqual({pb.get_width() for _, pb in laid}, {lod.get_width()},
                         "на жесте превью рисует не LOD-копию")
        self.assertEqual({pat.get_filter() for pat, _ in laid}, {cairo.FILTER_FAST})

    # ------------------------------------------------------ D: копия источника

    def test_a_big_source_gets_a_small_copy_and_it_is_reused(self):
        win = self.make_window()
        pixbuf = self.show_frame(win)
        lod = win._lod_pixbuf()
        self.assertIsNotNone(lod, "с источника 4024x1920 копия не строится")
        self.assertLess(lod.get_width(), pixbuf.get_width())
        self.assertLessEqual(max(lod.get_width(), lod.get_height()), gui.LOD_MAX_PX)
        self.assertIs(win._lod_pixbuf(), lod, "копия пересобирается на каждый кадр")

    def test_a_source_smaller_than_the_copy_gets_no_copy(self):
        """Замер: на 1280x1024 копия дороже пользы (25,90 мс против 24,02 мс)."""
        win = self.make_window()
        self.show_frame(win, self.small)
        self.assertIsNone(win._lod_pixbuf())

    def test_changing_the_picture_drops_the_copy(self):
        win = self.make_window()
        self.show_frame(win)
        first = win._lod_pixbuf()
        self.show_frame(win, self.other)
        second = win._lod_pixbuf()
        self.assertIsNot(second, first, "копия пережила смену картинки")
        self.assertLessEqual(max(second.get_width(), second.get_height()), gui.LOD_MAX_PX)

    def test_a_drag_paints_from_the_copy_and_rest_from_the_full_picture(self):
        win = self.make_window()
        pixbuf = self.show_frame(win)
        full = (pixbuf.get_width(), pixbuf.get_height())
        lod = win._lod_pixbuf()
        seen = self.blits(win)
        self.paint_stage(win)
        self.assertEqual(set(seen), {full}, "в покое стадия рисует не полный источник")
        win._gesture = True
        seen.clear()
        self.paint_stage(win)
        self.assertEqual(set(seen), {(lod.get_width(), lod.get_height())},
                         "на жесте стадия рисует не LOD-копию")

    def test_the_recipe_survives_the_gesture(self):
        """Ускорение не имеет права тронуть напечатанный рецепт нарезки."""
        win = self.make_window()
        pixbuf = self.show_frame(win)
        self.press(win)
        self.move(win, 360, 240)
        dragging = {key: win.slice_fields[key].get_text() for key in
                    ("mm_per_px", "focus", "shift")}
        self.release(win)
        self.assertEqual(dragging, {key: win.slice_fields[key].get_text() for key in
                                    ("mm_per_px", "focus", "shift")})
        seen = self.blits(win)
        self.paint_stage(win)
        self.assertEqual(set(seen), {(pixbuf.get_width(), pixbuf.get_height())},
                         "после тяги стадия осталась на LOD-копии")


if __name__ == "__main__":
    unittest.main()
