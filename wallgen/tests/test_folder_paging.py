"""Листание папки с фото под нарезку (п. 4 требований владельца от 28.11.2026).

В макете это `pickImages` / `stepFile` / `srcLabel` (`tools/wallfit-desk.html:1199-1216`):
список фильтруется и сортируется один раз при выборе папки, Prev/Next шагают по нему
**по кругу**, а счётчик говорит «3/27 · имяПапки». В браузере горячих клавиш не было
(стрелки уходят полю ввода), в GTK ←/→ добавлены — это единственное расхождение с макетом,
и оно зафиксировано тестом ниже.
"""

import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wallgen_app import slicer  # noqa: E402
from tests.test_window_sizing import _walk  # noqa: E402


class ListingTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(self._rm)
        for name in ("IMG_2.png", "IMG_10.png", "IMG_1.jpg", "заметки.txt",
                     "обложque.pdf", "mini.GIF", "схема.json"):
            (self.dir / name).write_bytes(b"x")
        (self.dir / "подпапка").mkdir()

    def _rm(self):
        import shutil

        shutil.rmtree(self.dir, ignore_errors=True)

    def test_only_images_survive_and_sort_is_numeric(self):
        """`10` идёт после `2`: обычный лексикографический порядок дал бы 10, 2, 3."""
        got = [p.name for p in slicer.listing(self.dir)]
        self.assertEqual(got, ["IMG_1.jpg", "IMG_2.png", "IMG_10.png", "mini.GIF"])

    def test_a_missing_or_empty_folder_is_no_files_not_an_error(self):
        self.assertEqual(slicer.listing(self.dir / "нет-такой"), [])
        empty = self.dir / "пусто"
        empty.mkdir()
        self.assertEqual(slicer.listing(empty), [])

    def test_a_file_path_instead_of_a_folder_lists_that_one_file(self):
        """Папка не обязательна: «фото» могло прилететь одиночным файлом."""
        got = slicer.listing(self.dir / "IMG_2.png")
        self.assertEqual([p.name for p in got], ["IMG_2.png"])


class StepTest(unittest.TestCase):
    def test_stepping_wraps_both_ways(self):
        self.assertEqual(slicer.step(0, 3, -1), 2)
        self.assertEqual(slicer.step(2, 3, 1), 0)
        self.assertEqual(slicer.step(1, 3, 1), 2)

    def test_stepping_without_files_stays_zero(self):
        self.assertEqual(slicer.step(0, 0, 1), 0)
        self.assertEqual(slicer.step(0, 0, -1), 0)


class CounterTest(unittest.TestCase):
    def test_counter_names_position_total_and_folder(self):
        self.assertEqual(slicer.count_label(2, 27, Path("/home/<user>/Рабочие снимки")),
                         "3/27 · Рабочие снимки")

    def test_counter_of_a_single_photo_says_there_is_no_folder(self):
        self.assertEqual(slicer.count_label(0, 1, None), "1/1 · без папки")

    def test_empty_list_is_called_out_in_words(self):
        self.assertEqual(slicer.count_label(0, 0, Path("/tmp")), "картинок не выбрано")


class WindowPagingTest(unittest.TestCase):
    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gio, Gtk

        self.Gtk, self.Gio = Gtk, Gio
        from wallgen_app import gui

        self.gui = gui
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(self._rm)
        for name in ("a.png", "b.png", "c.png"):
            (self.dir / name).write_bytes(b"x")

    def _rm(self):
        import shutil

        shutil.rmtree(self.dir, ignore_errors=True)

    def make_window(self):
        WindowPagingTest.seq += 1
        holder = {}
        app = self.Gtk.Application(
            application_id=f"ru.wallgen.test.paging{WindowPagingTest.seq}",
            flags=self.Gio.ApplicationFlags.NON_UNIQUE,
        )

        def on_activate(active_app):
            win = self.gui.MainWindow(active_app)
            win.show_all()
            holder["win"] = win
            active_app.quit()

        app.connect("activate", on_activate)
        app.run([])
        self.addCleanup(holder["win"].destroy)
        return holder["win"]

    def load(self, win, folder):
        win.folder_entry.set_text(str(folder))
        win._load_folder()

    def test_the_folder_row_lives_in_the_cutting_section(self):
        """Путь папки — в блоке «кадр», листание — на деке под предпросмотром (п. 2).

        Утро 28.11 держало стрелки под полями; вечер того же дня переселил их в
        транспорт «кассетного плеера», и проверяется здесь, что разделение не съехало
        обратно в блок «кадр» и не уехало в библиотеку.
        """
        win = self.make_window()
        self.assertIn(win.folder_entry, list(_walk(win.sections["frame"], self.Gtk)))
        deck = list(_walk(win.deck, self.Gtk))
        for name in ("prev_btn", "next_btn", "folder_count"):
            with self.subTest(name=name):
                self.assertIn(getattr(win, name), deck)

    def test_paging_is_inert_until_there_are_two_photos(self):
        """Одна фотография — листать нечего; кнопка не должна вести в никуда."""
        win = self.make_window()
        self.assertFalse(win.prev_btn.get_sensitive())
        self.assertFalse(win.next_btn.get_sensitive())
        one = self.dir / "одна"
        one.mkdir()
        (one / "x.png").write_bytes(b"x")
        self.load(win, one)
        self.assertFalse(win.prev_btn.get_sensitive())
        self.assertEqual(win.folder_count.get_text(), "1/1 · одна")

    def test_stepping_moves_the_frame_field_and_the_counter(self):
        win = self.make_window()
        self.load(win, self.dir)
        self.assertEqual(os.path.expanduser(win.slice_entry.get_text()),
                         str(self.dir / "a.png"))
        win.next_btn.clicked()
        self.assertEqual(os.path.expanduser(win.slice_entry.get_text()),
                         str(self.dir / "b.png"))
        self.assertEqual(win.folder_count.get_text(), "2/3 · " + self.dir.name)
        win.prev_btn.clicked()
        win.prev_btn.clicked()          # по кругу: из первой — в последнюю
        self.assertEqual(os.path.expanduser(win.slice_entry.get_text()),
                         str(self.dir / "c.png"))
        self.assertEqual(win.folder_count.get_text(), "3/3 · " + self.dir.name)

    def test_the_photo_being_paged_is_what_the_stage_shows(self):
        """Листание без картинки на стадии — это листание вслепую."""
        win = self.make_window()
        self.load(win, self.dir)
        self.assertEqual(win.preview, self.dir / "a.png")
        win.next_btn.clicked()
        self.assertEqual(win.preview, self.dir / "b.png")

    def test_a_folder_that_vanishes_leaves_the_field_alone_and_says_so(self):
        win = self.make_window()
        self.load(win, self.dir / "нет-такой")
        self.assertEqual(win.folder_count.get_text(), "картинок не выбрано")
        self.assertFalse(win.prev_btn.get_sensitive())

    def test_stray_files_of_other_kinds_do_not_enter_the_list(self):
        win = self.make_window()
        (self.dir / "инструкция.txt").write_bytes(b"x")
        self.load(win, self.dir)
        self.assertEqual(len(win.folder_files), 3)

    def test_arrow_keys_page_the_folder(self):
        """←/→ — то, ради чего листание в программе, а не в файловом менеджере."""
        from gi.repository import Gdk

        win = self.make_window()
        self.load(win, self.dir)
        win.next_btn.grab_focus()   # как после настоящего клика по «›»
        for key, want in ((Gdk.KEY_Right, "b.png"), (Gdk.KEY_Right, "c.png"),
                          (Gdk.KEY_Left, "b.png")):
            with self.subTest(key=key):
                event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
                event.keyval = key
                win.emit("key-press-event", event)
                self.assertEqual(Path(win.slice_entry.get_text()).name, want)

    def test_typing_in_a_field_does_not_page_the_folder(self):
        """Стрелка в поле двигает каретку; список фото не при чём."""
        from gi.repository import Gdk

        win = self.make_window()
        self.load(win, self.dir)
        win.slice_entry.grab_focus()
        event = Gdk.Event.new(Gdk.EventType.KEY_PRESS)
        event.keyval = Gdk.KEY_Right
        win.emit("key-press-event", event)
        self.assertEqual(Path(win.slice_entry.get_text()).name, "a.png")


if __name__ == "__main__":
    unittest.main()
