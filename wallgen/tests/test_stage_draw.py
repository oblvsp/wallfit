"""Отрисовка стадии: стол рисуется без исключения и красит те же цвета, что оболочка.

Живой прогон 28.11.2026 поймал `cr.show_text(x, y, text)` — у cairo такая
перегрузка отсутствует, и стадия оставалась чёрной. Тест рисует в образ в памяти,
поэтому проверяется и вызов, и пиксели.
"""

import json
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"


def _gtk():
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import Gio, GdkPixbuf, Gtk  # noqa: F401
    except Exception:
        return None
    return Gtk, GdkPixbuf, Gio


class StageDrawTest(unittest.TestCase):
    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        self.Gtk, self.GdkPixbuf, self.Gio = _gtk()
        if self.Gtk is None:
            self.skipTest("нет PyGObject/Gtk 3.0")
        import cairo

        self.cairo = cairo
        from wallgen_app import gui, wallfit

        self.gui = gui
        self.wallfit = wallfit

    def make_window(self):
        type(self).seq += 1
        holder = {}
        app = self.Gtk.Application(
            application_id=f"ru.wallgen.test.draw{type(self).seq}",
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

    def paint(self, win, width=900, height=700):
        surface = self.cairo.ImageSurface(self.cairo.FORMAT_ARGB32, width, height)
        cr = self.cairo.Context(surface)
        area = SimpleNamespace(get_allocation=lambda: SimpleNamespace(width=width, height=height))
        win._on_stage_draw(area, cr)
        surface.flush()
        return surface

    def colors(self, surface):
        buf = surface.get_data()
        step = 4 * 7
        seen = set()
        for i in range(0, len(buf), step):
            b, g, r = buf[i], buf[i + 1], buf[i + 2]
            seen.add((r, g, b))
        return seen

    def test_the_desk_is_painted_in_the_shell_colors(self):
        win = self.make_window()
        win.desk = self.wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))
        win._source_pixbuf = lambda: self.GdkPixbuf.Pixbuf.new(
            self.GdkPixbuf.Colorspace.RGB, False, 8, 256, 128)
        colors = self.colors(self.paint(win))
        green = (0x4E, 0xC2, 0x7F)     # --ok: контур панели в оболочке
        self.assertIn(green, colors, "ни одна панель не обведена цветом стола")
        self.assertIn((0x14, 0x16, 0x1A), colors, "фон стадии не тон --bg")

    def test_no_desk_leaves_the_refusal_word_not_a_crash(self):
        win = self.make_window()
        win.desk = None
        win._current_desk = lambda: None
        colors = self.colors(self.paint(win))
        self.assertIn((0x14, 0x16, 0x1A), colors)
        self.assertNotIn((0x4E, 0xC2, 0x7F), colors,
                         "без измеренного стола стадия не рисует панели")

    def test_a_tiny_stage_does_not_raise(self):
        """Стадия 1x1 px бывает в момент складки: деления на ноль тут быть не должно."""
        win = self.make_window()
        win.desk = self.wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))
        win._source_pixbuf = lambda: self.GdkPixbuf.Pixbuf.new(
            self.GdkPixbuf.Colorspace.RGB, False, 8, 16, 16)
        self.paint(win, 1, 1)


if __name__ == "__main__":
    unittest.main()
