"""Режимы окна: три страницы рельса и список кнопки режима в шапке.

Решение владельца от 28.11.2026 (правки, п. 1–2): шесть секций в одном рельсе
превратились в восемь экранов, до библиотеки нельзя было доползти, а кадр резался
вслепую. Теперь рельс = страница одного из трёх режимов, а режим и библиотека
обоев лежат в списке кнопки режима в левом углу шапки. Вечером того же дня
(п. 3) в список добавился четвёртый пункт — «библиотека»: он не страница, а режим,
занимающий место предпросмотра, поэтому страниц стека по-прежнему три.
"""

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_window_sizing import _walk  # noqa: E402

MODES = ("wallfit", "wallgen", "wallai")
SHELL = Path(__file__).resolve().parents[2] / "tools" / "wallfit-desk.html"


class ModesTest(unittest.TestCase):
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

    def make_window(self):
        ModesTest.seq += 1
        holder = {}
        app = self.Gtk.Application(
            application_id=f"ru.wallgen.test.modes{ModesTest.seq}",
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

    # ------------------------------------------------------------ страницы

    def test_the_rail_holds_exactly_three_mode_pages(self):
        win = self.make_window()
        # у Gtk.Stack нет get_child_name: имя проверяют через get_child_by_name
        found = {name for name in MODES if win.pages.get_child_by_name(name) is not None}
        self.assertEqual(found, set(MODES))
        self.assertEqual(len(win.pages.get_children()), len(MODES))
        self.assertIn(win.pages, list(_walk(win.rail, self.Gtk)),
                      "страницы уехали из рельса")

    def test_the_desk_table_is_on_the_cutting_page(self):
        win = self.make_window()
        page = win.pages.get_child_by_name("wallfit")
        self.assertIn(win.sections["desk"], list(_walk(page, self.Gtk)))

    def test_generation_controls_are_on_the_wallgen_page(self):
        win = self.make_window()
        page = win.pages.get_child_by_name("wallgen")
        walked = list(_walk(page, self.Gtk))
        self.assertIn(win.gen_btn, walked)
        self.assertIn(win.style_combo, walked)

    def test_the_ai_page_says_the_backend_is_missing(self):
        """Честность страницы: кадр приносит внешний чат, внутри окна сети нет."""
        win = self.make_window()
        page = win.pages.get_child_by_name("wallai")
        texts = " ".join(w.get_text() for w in _walk(page, self.Gtk)
                         if isinstance(w, self.Gtk.Label) and w.get_text()).lower()
        self.assertIn("не подключ", texts)
        self.assertTrue(win.ai_pack_btn.get_sensitive(),
                        "упаковка готовых кадров не требует сети и обязана быть доступна")

    # ------------------------------------------------------- переключатель

    def test_the_mode_button_is_the_default_mode_on_the_left(self):
        win = self.make_window()
        bar = win.header
        btn = win.mode_btn
        self.assertIsInstance(btn, self.Gtk.MenuButton)
        # Правка 29.11: подпись кнопки — текущий режим, а не имя программы.
        self.assertEqual(btn.get_label(), "WallFit")
        # `child_get_property` возвращает int, а не член enum
        self.assertEqual(bar.child_get_property(btn, "pack-type"),
                         int(self.Gtk.PackType.START))

    def test_the_mode_list_names_the_modes_and_the_library(self):
        """Список = `#studioPop`: четыре `input[name=mode]`, а не меню из «w».

        Четвёртый — «библиотека» (правка 28.11, вечер, п. 3): он не страница рельса,
        а режим, занимающий место предпросмотра, поэтому страниц стека остаётся три.
        """
        win = self.make_window()
        self.assertIsNone(win.mode_btn.get_popup(), "от «w» осталась выпадающая менюшка")
        labels = [w.get_label() for w in _walk(win.mode_btn.get_popover(), self.Gtk)
                  if isinstance(w, self.Gtk.RadioButton)]
        self.assertEqual(len(labels), len(MODES) + 1)
        self.assertEqual(
            len(SHELL.read_text(encoding="utf-8").split('name="mode"')) - 1, len(labels),
            "число режимов в окне разошлось с макетом")
        for name in MODES:
            # правка 29.11 (ночь): список подписан именами режимов (`WallFit`), ключ
            # режима узнаётся в них без регистра
            self.assertIn(True, [name in text.lower() for text in labels],
                          f"режима {name} нет в списке: {labels}")

    def test_picking_a_mode_shows_its_page(self):
        win = self.make_window()
        for name in MODES:
            win.set_mode(name)
            self.assertEqual(win.pages.get_visible_child_name(), name)

    def test_the_window_opens_on_the_cutting_mode(self):
        win = self.make_window()
        self.assertEqual(win.pages.get_visible_child_name(), "wallfit")

    # ---------------------------------------------------------- библиотека

    def test_the_library_is_in_the_header_list_not_in_the_rail(self):
        """П. 1: список обоев вне страниц и вне рельса — в нём остаётся место полям."""
        win = self.make_window()
        pop = list(_walk(win.mode_btn.get_popover(), self.Gtk))
        self.assertTrue(any(w is win.lib_box for w in pop),
                        "библиотека не в списке шапки")
        for name in MODES:
            with self.subTest(mode=name):
                win.set_mode(name)
                self.assertNotIn(win.lib_box, list(_walk(win.pages, self.Gtk)),
                                 "список обоев спрятан внутри страницы режима")
                self.assertNotIn(win.lib_box, list(_walk(win.rail, self.Gtk)),
                                 "список остался в рельсе")

    def test_apply_and_delete_stay_next_to_the_list(self):
        win = self.make_window()
        walked = list(_walk(win.lib_box, self.Gtk))
        self.assertIn(win.btn_apply, walked)
        self.assertIn(win.btn_delete, walked)

    def test_rotation_and_actions_left_the_rail(self):
        """Оборот переехал в настройки, действия — в меню: рельс только про режимы."""
        win = self.make_window()
        self.assertNotIn("rotation", win.sections)
        self.assertNotIn("actions", win.sections)
        labels = [i.get_label() for i in win.menu_btn.get_popup().get_children()
                  if isinstance(i, self.Gtk.MenuItem)]
        self.assertIn("сменить сейчас", labels)
        self.assertIn("удалить все сгенерированные", labels)

    def test_nothing_is_lost_from_the_rotation_controls(self):
        """хранить / перегенерировать / стили живут в диалоге настроек."""
        win = self.make_window()
        dlg = win._settings_dialog()
        walked = list(_walk(dlg, self.Gtk))
        self.assertIn(win.keep_spin, walked)
        self.assertIn(win.regen_check, walked)
        self.assertIn(win.style_box, walked)
        dlg.destroy()


if __name__ == "__main__":
    unittest.main()
