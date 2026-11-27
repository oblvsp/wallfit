"""Окно wallgen-gui обязано влезать в монитор, а не растягиваться его натуральной высотой.

Снимок стола 27.11.2026: узкая панель 1024 px (DP-5), самая низкая 1080 px (DP-2),
strut нижней панели Cinnamon съедает ~41 px рабочей области. До правки
WM_NORMAL_HINTS окна был `minimum size: 1124 by 1299` — Muffin не мог ни
развернуть окно, ни уместить его на панели, поэтому maximize возвращал почти
натуральный размер, а размещение уезжало за левый край канвы (x = -115).
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Границы выведены из снимка стола 27.11.2026 и оставляют окно целиком на любой
# из трёх панелей: 960 = 1024 (ширина узкой DP-5) − 52 (тень CSD),
# 980 ≈ 1080 (высота DP-2) − 41 (strut нижней панели) − 52 (тень CSD).
MAX_MIN_WIDTH = 960
MAX_MIN_HEIGHT = 980


def _gtk():
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gio, Gtk  # noqa: F401
    except Exception:
        return None
    return Gio, Gtk


def _has_scrolled_window(widget, Gtk):
    """Есть ли в дереве виджета прокручиваемая область (Viewport считается)."""
    if isinstance(widget, Gtk.ScrolledWindow):
        return True
    if not isinstance(widget, Gtk.Container):
        return False
    return any(_has_scrolled_window(child, Gtk) for child in widget.get_children())


class WindowSizingTest(unittest.TestCase):
    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        mods = _gtk()
        if mods is None:
            self.skipTest("нет PyGObject/Gtk 3.0")
        self.Gio, self.Gtk = mods
        from wallgen_app import gui

        self.gui = gui

    def make_window(self):
        """Окно строится в do_activate: вне запущенного приложения GTK ругается."""
        WindowSizingTest.seq += 1
        holder = {}

        app = self.Gtk.Application(
            application_id=f"ru.wallgen.test.sizing{WindowSizingTest.seq}",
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

    def test_min_size_fits_the_smallest_screen(self):
        win = self.make_window()
        for name in ("library", "generate"):
            with self.subTest(page=name):
                win.stack.set_visible_child_name(name)
                minimum = win.get_preferred_size()[0]
                self.assertLessEqual(
                    minimum.width,
                    MAX_MIN_WIDTH,
                    f"минимальная ширина окна {minimum.width} px не влезает в узкую панель",
                )
                self.assertLessEqual(
                    minimum.height,
                    MAX_MIN_HEIGHT,
                    f"минимальная высота окна {minimum.height} px не влезает в низкую панель",
                )

    def test_default_size_fits_the_narrowest_panel(self):
        win = self.make_window()
        width, height = win.get_default_size()
        self.assertLessEqual(width, MAX_MIN_WIDTH, "стартовая ширина не влезает в DP-5")
        self.assertLessEqual(height, MAX_MIN_HEIGHT, "стартовая высота не влезает в DP-2")

    def test_hidden_page_does_not_inflate_the_window(self):
        win = self.make_window()
        self.assertFalse(
            win.stack.get_vhomogeneous(),
            "vhomogeneous stack считает минимум по скрытой странице «Генерация»",
        )

    def test_slice_button_sits_left_of_the_page_switcher(self):
        """Кнопка нарезки — действие, а не страница: она левее переключателя."""
        win = self.make_window()
        kids = win.header_box.get_children()
        self.assertIn(win.slice_btn, kids, "кнопки нарезки в шапке нет вовсе")
        switchers = [k for k in kids if isinstance(k, self.Gtk.StackSwitcher)]
        self.assertEqual(len(switchers), 1)
        self.assertLess(
            kids.index(win.slice_btn),
            kids.index(switchers[0]),
            "кнопка «Нарезать» правее переключателя страниц",
        )

    def test_slicer_dialog_stays_inside_the_panel(self):
        """Строк в диалоге больше, чем выносливая высота панели, — поэтому прокрутка."""
        win = self.make_window()
        dlg = win._slicer_dialog()
        self.addCleanup(dlg.destroy)
        width, height = dlg.get_default_size()
        self.assertLessEqual(width, MAX_MIN_WIDTH, "диалог шире узкой панели")
        self.assertLessEqual(height, MAX_MIN_HEIGHT, "диалог выше низкой панели")
        self.assertTrue(
            _has_scrolled_window(dlg, self.Gtk),
            "поля диалога без ScrolledWindow вытянут окно за край экрана",
        )


if __name__ == "__main__":
    unittest.main()
