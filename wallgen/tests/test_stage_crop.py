"""Стадия в режиме нарезки: кадр двигают и крутят мышью, а поля секции за ним успевают.

Порядок цифр — из `tools/wallfit-desk.html`: тяга считается ОТ НАЧАЛА движения и
магнит накладывается поверх (1287-1301), колесо множит масштаб вокруг точки стола под
курсором (1302-1314). В окне нет отдельного состояния кадра: три поля секции и есть
кадр, поэтому тяга обязана вернуть в поля ровно тот рецепт, который `deskview` печатает
для нового окна. Живой стол и живой фон тесты не трогают: раскладка кладётся фикстурой.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wallgen_app import deskview, gui, wallfit  # noqa: E402  # сначала gui: он зовёт require_version("3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, Gtk  # noqa: E402

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"
PHOTO_W, PHOTO_H = 1006, 480          # четверть канвы, чтобы cover дал 1.1958 мм/px


class StageCropTest(unittest.TestCase):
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
        self.other = self.dir / "готовые-обои.png"
        GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, 4024, 1920) \
            .savev(str(self.other), "png", [], [])

    def _rm(self):
        import shutil

        shutil.rmtree(self.dir, ignore_errors=True)

    def make_window(self):
        StageCropTest.seq += 1
        holder = {}
        app = Gtk.Application(
            application_id=f"ru.wallgen.test.crop{StageCropTest.seq}",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )

        def on_activate(active_app):
            win = gui.MainWindow(active_app)
            win.show_all()
            win.desk = self.desk          # без обращения к живому столу
            holder["win"] = win
            active_app.quit()

        app.connect("activate", on_activate)
        app.run([])
        self.addCleanup(holder["win"].destroy)
        return holder["win"]

    def show_frame(self, win, path=None):
        """Как после выбора папки: фото в поле «фото» и на стадии."""
        path = path or self.photo
        win.slice_entry.set_text(str(path))
        win.preview = Path(path)
        win.pixmap = None
        return win._source_pixbuf()

    def crop(self, win, pixbuf):
        return win._frame_crop(self.desk, pixbuf)

    def press(self, win, x, y):
        event = Gdk.Event.new(Gdk.EventType.BUTTON_PRESS)
        event.x, event.y, event.button = x, y, 1
        event.state = Gdk.ModifierType.BUTTON1_MASK
        win.stage.emit("button-press-event", event)

    def move(self, win, x, y):
        event = Gdk.Event.new(Gdk.EventType.MOTION_NOTIFY)
        event.x, event.y = x, y
        event.state = Gdk.ModifierType.BUTTON1_MASK
        win.stage.emit("motion-notify-event", event)

    def release(self, win, x, y):
        event = Gdk.Event.new(Gdk.EventType.BUTTON_RELEASE)
        event.x, event.y, event.button = x, y, 1
        win.stage.emit("button-release-event", event)

    def wheel(self, win, x, y, direction):
        event = Gdk.Event.new(Gdk.EventType.SCROLL)
        event.x, event.y = x, y
        event.direction = direction
        win.stage.emit("scroll-event", event)

    # ------------------------------------------------------------- подписка

    def test_the_stage_listens_for_drag_and_wheel(self):
        """Без маски событий рисовать нечего: GTK ни тяги, ни колеса не отдаст."""
        win = self.make_window()
        mask = win.stage.get_events()
        for bit in (Gdk.EventMask.BUTTON_PRESS_MASK, Gdk.EventMask.BUTTON_RELEASE_MASK,
                    Gdk.EventMask.POINTER_MOTION_MASK, Gdk.EventMask.BUTTON_MOTION_MASK,
                    Gdk.EventMask.SCROLL_MASK):
            with self.subTest(bit=bit):
                self.assertTrue(mask & bit)

    # ------------------------------------------------------------- посев

    def test_the_crop_is_seeded_from_the_fields_not_a_cache(self):
        """Поле масштаба при выборе фото = кадр по краям стола (п. 8), а не cover."""
        win = self.make_window()
        pixbuf = self.show_frame(win)
        seeded = float(deskview.edges_view(self.desk, PHOTO_W, PHOTO_H)
                       .to_fields()["mm_per_px"])
        self.assertAlmostEqual(self.crop(win, pixbuf).mm_per_px, seeded, places=12)
        win.slice_fields["mm_per_px"].set_text("1.0")
        self.assertAlmostEqual(self.crop(win, pixbuf).mm_per_px, 1.0, places=12)

    def test_finished_wallpapers_are_not_cropped(self):
        """Кроить обои из библиотеки второй раз нельзя: их окно — окно канвы."""
        win = self.make_window()
        self.show_frame(win)
        win.preview = self.other
        self.assertIsNone(self.crop(win, GdkPixbuf.Pixbuf.new_from_file(str(self.other))))

    def test_typing_the_photo_path_is_what_the_stage_shows(self):
        """Путь вводят не только кнопкой «файл…»: поле «фото» и есть картинка стадии."""
        win = self.make_window()
        win.preview = self.other
        win.slice_entry.set_text(str(self.photo))
        self.assertEqual(win.preview, self.photo)
        self.assertIsNotNone(self.crop(win, win._source_pixbuf()))

    def test_a_half_typed_path_leaves_the_stage_alone(self):
        """Печатать начинают с каталога: полпути не должны ронять картинку стадии."""
        win = self.make_window()
        win.preview = self.other
        win.slice_entry.set_text(str(self.photo)[:-4])
        self.assertEqual(win.preview, self.other)

    # ------------------------------------------------- неразобранное поле (рецензия 7, §3.1)

    def field(self, win, key):
        return win.slice_fields[key].get_style_context()

    def test_garbage_in_the_scale_field_leaves_the_frame_alone(self):
        """Макет на битый ввод игнорит правку (`onMpp`, 1748), а не пересаживает кадр.

        молчаливый откат к «по краям стола» и есть та рассинхронизация, из-за которой
        строка состояния печатала масштаб, которого в поле нет.
        """
        win = self.make_window()
        pixbuf = self.show_frame(win)
        before = self.crop(win, pixbuf)
        win.slice_fields["mm_per_px"].set_text("полпикселя")
        win._apply_verdict()
        after = self.crop(win, pixbuf)
        self.assertEqual((after.mm_per_px, after.x_px, after.y_px),
                         (before.mm_per_px, before.x_px, before.y_px))
        self.assertTrue(self.field(win, "mm_per_px").has_class("bad"))
        self.assertIn(f"{before.mm_per_px:.6f}", win.verdict_label.get_text())

    def test_a_valid_number_clears_the_mark(self):
        win = self.make_window()
        self.show_frame(win)
        win.slice_fields["mm_per_px"].set_text("нет")
        win._apply_verdict()
        self.assertTrue(self.field(win, "mm_per_px").has_class("bad"))
        win.slice_fields["mm_per_px"].set_text("1.0")
        win._apply_verdict()
        self.assertFalse(self.field(win, "mm_per_px").has_class("bad"))

    def test_a_comma_and_a_dot_seed_the_same_frame(self):
        """Запятая — десятичный разделитель: `type=number` в макете её принимает."""
        win = self.make_window()
        pixbuf = self.show_frame(win)
        win.slice_fields["mm_per_px"].set_text("0,5")
        win._apply_verdict()
        comma = self.crop(win, pixbuf)
        win.slice_fields["mm_per_px"].set_text("0.5")
        win._apply_verdict()
        dot = self.crop(win, pixbuf)
        self.assertEqual((comma.mm_per_px, comma.x_px, comma.y_px),
                         (dot.mm_per_px, dot.x_px, dot.y_px))
        self.assertFalse(self.field(win, "mm_per_px").has_class("bad"))

    def test_the_upscale_ceiling_reads_a_comma_too(self):
        """Контроль рецензента: `9` и `9,5` в потолке дают один и тот же rc 0."""
        win = self.make_window()
        self.show_frame(win)
        for text in ("9", "9,5"):
            with self.subTest(потолок=text):
                win.slice_fields["allow_upscale"].set_text(text)
                win._apply_verdict()
                self.assertIn("rc 0", win.verdict_label.get_text())
                self.assertFalse(self.field(win, "allow_upscale").has_class("bad"))

    # ----------------------------------------------- таблица «что видно» (рецензия 7, §4, §3.2)

    def test_the_seeded_frame_reports_the_width_it_has(self):
        """Ячейка «источник» = ширина файла, а не ширина плюс пиксель округления поля."""
        win = self.make_window()
        self.show_frame(win)
        win._apply_verdict()
        self.assertEqual(win.read_cells["источник"].get_text(), "1006x444 px")

    def test_the_verdict_row_names_the_door_that_refused(self):
        """Отказ по апскейлу: стол накрыт, но источник мал — «вердикт» обязан быть красным."""
        win = self.make_window()
        self.show_frame(win)
        win._apply_verdict()
        cell = win.read_cells["вердикт"]
        self.assertIn("rc 8", win.verdict_label.get_text())
        self.assertIn("апскейл", cell.get_text())
        self.assertTrue(cell.get_style_context().has_class("bad"))

    # ------------------------------------------------------------- тяга

    def test_dragging_the_stage_pans_the_frame_and_writes_the_recipe(self):
        win = self.make_window()
        pixbuf = self.show_frame(win)
        alloc = win.stage.get_allocation()
        view = deskview.fit_mm(self.desk, alloc.width, alloc.height)
        start = self.crop(win, pixbuf)
        before = win.slice_fields["shift"].get_text()

        self.press(win, 60.0, 60.0)
        self.move(win, 60.0 + 40.0 * view.scale, 60.0)     # 40 мм стола вправо
        self.release(win, 60.0 + 40.0 * view.scale, 60.0)

        got = self.crop(win, pixbuf)
        self.assertEqual(got.mm_per_px, float(start.to_fields()["mm_per_px"]))
        # позиция живёт в напечатанных миллиметрах: шаг `shift` = 0,001 мм.
        self.assertLess(abs(got.x_px - (start.x_px - 40.0 / start.mm_per_px)),
                        0.001 / got.mm_per_px)
        self.assertNotEqual(win.slice_fields["shift"].get_text(), before)
        self.assertEqual(win.slice_fields["shift"].get_text(), got.to_fields()["shift"])
        self.assertEqual(win.slice_fields["focus"].get_text(), "0,0")

    def test_the_magnet_pulls_a_panel_edge_within_eight_millimetres(self):
        """Магнит — поверх сырой позиции и он же на отпускании, как `snap(raw, img)` (1296)."""
        win = self.make_window()
        pixbuf = self.show_frame(win)
        mpp = deskview.fit_cover(self.desk, PHOTO_W, PHOTO_H).mm_per_px
        inv = 1.0 / mpp
        # правый край кадра к правому краю DP-2: цель 1006 − (893 − 20)·inv
        target = PHOTO_W - (315.0 + 598.0 - self.desk.left_mm) * inv
        near = deskview.CropView(mpp, target + 2.0 * inv, 0.0)   # 2 мм от цели — в радиусе
        win.slice_fields["mm_per_px"].set_text(near.to_fields()["mm_per_px"])
        win.slice_fields["focus"].set_text("0,0")
        win.slice_fields["shift"].set_text(near.to_fields()["shift"])
        self.assertAlmostEqual(self.crop(win, pixbuf).x_px, near.x_px, places=2)

        self.press(win, 80.0, 80.0)
        self.move(win, 80.0, 80.0)
        self.release(win, 80.0, 80.0)
        self.assertAlmostEqual(self.crop(win, pixbuf).x_px, target, places=2)

    def test_five_millimetres_is_inside_the_magnet_now(self):
        """Правка владельца 28.11: радиус 8 мм. 5 мм старым допуском не ловились."""
        win = self.make_window()
        pixbuf = self.show_frame(win)
        mpp = deskview.fit_cover(self.desk, PHOTO_W, PHOTO_H).mm_per_px
        inv = 1.0 / mpp
        target = PHOTO_W - (315.0 + 598.0 - self.desk.left_mm) * inv
        near = deskview.CropView(mpp, target + 5.0 * inv, 0.0)
        win.slice_fields["mm_per_px"].set_text(near.to_fields()["mm_per_px"])
        win.slice_fields["focus"].set_text("0,0")
        win.slice_fields["shift"].set_text(near.to_fields()["shift"])

        self.press(win, 80.0, 80.0)
        self.move(win, 80.0, 80.0)
        self.release(win, 80.0, 80.0)
        self.assertAlmostEqual(self.crop(win, pixbuf).x_px, target, places=2)

    # --------------------------------------------------------- метка магнита

    def paint(self, win, marks: bool = True):
        """Стадия на бумажный surface — те же координаты, что видит экран.

        `marks=False` — тот же кадр без меток: сравнивать их нужно между собой, иначе
        «розовый» ищется в произвольном пикселе обоев, а не в том, что изменила линия.
        """
        from types import SimpleNamespace

        import cairo
        alloc = win.stage.get_allocation()
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, alloc.width, alloc.height)
        held = win.snap_marks
        if not marks:
            win.snap_marks = []
        try:
            win._on_stage_draw(SimpleNamespace(get_allocation=lambda: alloc),
                               cairo.Context(surface))
        finally:
            win.snap_marks = held
        surface.flush()
        return surface, alloc

    def pixel(self, surface, x, y):
        buf = surface.get_data()
        i = int(y) * surface.get_stride() + int(x) * 4
        return (buf[i + 2], buf[i + 1], buf[i])

    @staticmethod
    def is_mark(rgb):
        """Розовый при любом покрытии: у `#ff4fd8` и r, и b заметно больше g.

        Прежний признак `g / r <= 0,5` ловил линию только над тёмным кадром: при 60 %
        покрытия линией пикселя светлых обоев выходит (164, 96, 156) — g/r 0,59.
        Зелёную рамку панели (`#4ec27f`, r < g) и серый текст он не путает с меткой.
        """
        r, g, b = rgb
        return r - g > 40 and b - g > 30

    def mark_column(self, surface, vx, y):
        """Пять пикселей вокруг расчётного края: {x: rgb} — метка тоньше пикселя."""
        return {x: self.pixel(surface, x, int(y)) for x in range(int(vx) - 2, int(vx) + 3)}

    def test_a_snapped_edge_is_marked_on_the_stage(self):
        """Метка прилипания из макета (880): линия `#ff4fd8` ровно по краю панели."""
        win = self.make_window()
        self.show_frame(win)
        mpp = deskview.fit_cover(self.desk, PHOTO_W, PHOTO_H).mm_per_px
        target = PHOTO_W - (913.0 - self.desk.left_mm) / mpp
        win.slice_fields["mm_per_px"].set_text(f"{mpp:.6f}")
        win.slice_fields["focus"].set_text("0,0")
        win.slice_fields["shift"].set_text(
            deskview.CropView(mpp, target + 2.0 / mpp, 0.0).to_fields()["shift"])
        self.press(win, 80.0, 80.0)
        self.move(win, 80.0, 80.0)
        self.release(win, 80.0, 80.0)

        surface, alloc = self.paint(win)
        bare, _ = self.paint(win, marks=False)
        view = deskview.fit_mm(self.desk, alloc.width, alloc.height)
        self.assertEqual([(m.axis, m.mm) for m in win.snap_marks],
                         [("x", 913.0), ("y", 0.0)])
        vx = view.x(913.0)
        self.assertLess(vx, alloc.width - 3, "метка уехала за край стадии")
        for part in (0.1, 0.35, 0.6, 0.85):
            y = view.y(self.desk.top_mm + part * self.desk.height_mm)
            col = self.mark_column(surface, vx, y)
            hits = [x for x, rgb in col.items()
                    if self.is_mark(rgb) and not self.is_mark(self.pixel(bare, x, y))]
            with self.subTest(доля=y / alloc.height):
                self.assertTrue(hits, f"на высоте {part:.0%} линии прилипания нет: "
                               f"{col} против {self.mark_column(bare, vx, y)}")
                self.assertLessEqual(min(abs(x - vx) for x in hits), 1.5,
                                     f"линия в {min(hits) - vx:+.1f} px от края DP-2")

    def test_the_wheel_takes_the_snap_marks_off(self):
        """Масштаб руками: края кадра уезжают сами — метки снимаются, а не пересчитываются."""
        win = self.make_window()
        self.show_frame(win)
        mpp = deskview.fit_cover(self.desk, PHOTO_W, PHOTO_H).mm_per_px
        target = PHOTO_W - (913.0 - self.desk.left_mm) / mpp
        win.slice_fields["mm_per_px"].set_text(f"{mpp:.6f}")
        win.slice_fields["focus"].set_text("0,0")
        win.slice_fields["shift"].set_text(
            deskview.CropView(mpp, target + 2.0 / mpp, 0.0).to_fields()["shift"])
        self.press(win, 80.0, 80.0)
        self.move(win, 80.0, 80.0)
        self.release(win, 80.0, 80.0)
        self.assertTrue(win.snap_marks)

        alloc = win.stage.get_allocation()
        self.wheel(win, alloc.width / 2, alloc.height / 2, Gdk.ScrollDirection.UP)
        surface, alloc = self.paint(win)
        view = deskview.fit_mm(self.desk, alloc.width, alloc.height)
        for part in (0.1, 0.35, 0.6, 0.85):
            y = view.y(self.desk.top_mm + part * self.desk.height_mm)
            col = self.mark_column(surface, view.x(913.0), y)
            with self.subTest(доля=y / alloc.height):
                self.assertFalse([x for x, rgb in col.items() if self.is_mark(rgb)],
                                 f"после колеса метка осталась на высоте {part:.0%}: {col}")

    # ------------------------------------------------------------- колесо

    def test_wheel_zooms_around_the_point_under_the_cursor(self):
        win = self.make_window()
        pixbuf = self.show_frame(win)
        alloc = win.stage.get_allocation()
        view = deskview.fit_mm(self.desk, alloc.width, alloc.height)
        cx, cy = alloc.width * 0.6, alloc.height * 0.5
        rel_x = (cx - view.ox) / view.scale - self.desk.left_mm
        rel_y = (cy - view.oy) / view.scale - self.desk.top_mm
        before = self.crop(win, pixbuf)
        src_x = before.x_px + rel_x / before.mm_per_px
        src_y = before.y_px + rel_y / before.mm_per_px

        self.wheel(win, cx, cy, Gdk.ScrollDirection.UP)

        after = self.crop(win, pixbuf)
        self.assertLess(after.mm_per_px, before.mm_per_px)
        # `places=2`: кадр после прокрутки читается из напечатанного рецепта
        # (масштаб — 6 знаков, сдвиг — 3 знака в мм), шум округления — тысячные доли пикселя.
        self.assertAlmostEqual(after.x_px + rel_x / after.mm_per_px, src_x, places=2)
        self.assertAlmostEqual(after.y_px + rel_y / after.mm_per_px, src_y, places=2)
        self.assertEqual(after.mm_per_px, float(win.slice_fields["mm_per_px"].get_text()))

    def test_wheel_down_widens_the_frame(self):
        win = self.make_window()
        pixbuf = self.show_frame(win)
        alloc = win.stage.get_allocation()
        before = self.crop(win, pixbuf)
        self.wheel(win, alloc.width / 2, alloc.height / 2, Gdk.ScrollDirection.DOWN)
        self.assertGreater(self.crop(win, pixbuf).mm_per_px, before.mm_per_px)

    # ------------------------------------------------------------- границы

    def test_the_stage_is_inert_on_another_page(self):
        """На странице генерации стадия показывает обои, а не кадр — тяга ничего не пишет."""
        win = self.make_window()
        self.show_frame(win)
        win.set_mode("wallgen")
        fields = {key: w.get_text() if isinstance(w, Gtk.Entry) else ""
                  for key, w in win.slice_fields.items()}
        self.press(win, 60.0, 60.0)
        self.move(win, 260.0, 160.0)
        self.release(win, 260.0, 160.0)
        self.wheel(win, 100.0, 100.0, Gdk.ScrollDirection.UP)
        for key, want in fields.items():
            with self.subTest(key=key):
                got = win.slice_fields[key]
                self.assertEqual(got.get_text() if isinstance(got, Gtk.Entry) else "", want)

    def test_writing_the_crop_clears_the_gravity(self):
        """`--focus` и `--gravity` несовместимы (rc 2): рецепт после тяги обязан быть единым."""
        win = self.make_window()
        self.show_frame(win)
        gravity = win.slice_fields["gravity"]
        self.assertTrue(isinstance(gravity, Gtk.ComboBoxText))
        gravity.set_active_id("top")
        alloc = win.stage.get_allocation()
        self.press(win, 60.0, 60.0)
        self.move(win, 60.0 + 20.0 * deskview.fit_mm(self.desk, alloc.width, alloc.height).scale,
                  60.0)
        self.release(win, 0.0, 0.0)
        self.assertEqual(gravity.get_active_id(), "")

    def test_a_frame_photo_paints_the_whole_frame(self):
        """План рисования: у кадра окон панелей нет — на стадию идёт весь кадр (п. 3)."""
        win = self.make_window()
        pixbuf = self.show_frame(win)
        view, boxes, frame, windows = win._paint_plan(win.stage, self.desk, pixbuf)
        crop = self.crop(win, pixbuf)
        self.assertEqual(windows, [], "нарезка рисуется по окнам панелей")
        self.assertEqual(frame[0].mm_per_px, crop.mm_per_px)
        mm = crop.photo_rect(self.desk, pixbuf.get_width(), pixbuf.get_height())
        self.assertEqual((frame[1].x, frame[1].y, frame[1].w, frame[1].h),
                         (view.x(mm.x), view.y(mm.y), mm.w * view.scale, mm.h * view.scale))
        # окно DP-2 по-прежнему считается из кадра: именно оно уйдёт в файл
        panel = next(p for p in self.desk.panels if p.name == "DP-2")
        box = next(b for b in boxes if b.name == "DP-2")
        src = crop.src_rect(self.desk, panel)
        self.assertNotEqual((src.x, src.y), (box.crop[0], box.crop[1]))

        win.preview = self.other
        still, boxes, frame, windows = win._paint_plan(win.stage, self.desk,
                                                       GdkPixbuf.Pixbuf.new_from_file(
                                                           str(self.other)))
        self.assertIsNone(frame)
        self.assertEqual([(b.name, src) for b, src in windows],
                         [(b.name, b.crop) for b in boxes])

    def test_a_photo_that_is_not_the_frame_field_leaves_the_crop_alone(self):
        """Тяга по картинке из библиотеки не должна переписывать кадр нарезки."""
        win = self.make_window()
        self.show_frame(win)
        win.preview = self.other
        before = {key: win.slice_fields[key].get_text()
                  for key in ("mm_per_px", "focus", "shift")}
        alloc = win.stage.get_allocation()
        view = deskview.fit_mm(self.desk, alloc.width, alloc.height)
        self.press(win, 60.0, 60.0)
        self.move(win, 60.0 + 30.0 * view.scale, 60.0)
        self.release(win, 0.0, 0.0)
        for key, want in before.items():
            with self.subTest(key=key):
                self.assertEqual(win.slice_fields[key].get_text(), want)


if __name__ == "__main__":
    unittest.main()
