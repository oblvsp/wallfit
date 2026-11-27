"""Вид окна = токены `tools/wallfit-desk.html`, а не текущая палитра обоев.

Палитра (`v0`/`v1`/…) красит обои и остаётся в их конфигах; окно с 28.11.2026
выглядит одинаково при любой из них — иначе переключение цвета обоев перекрашивало
бы и интерфейс, а в оболочке такого переключателя нет.
"""

import inspect
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import gui, palettes

SHELL = Path(__file__).resolve().parents[2] / "tools" / "wallfit-desk.html"

# цвета, которые оболочка объявляет в :root и на которых держится её вид
TOKENS = {
    "bg": "#14161a",
    "fg": "#d8dce3",
    "dim": "#8b93a1",
    "ok": "#4ec27f",
    "cut": "#3fa7ff",
    "ext": "#ff6b57",
    "line": "#2b2f37",
    "surface": "#1e222a",
    "hover": "#4a5364",
}


class LookCase(unittest.TestCase):
    def setUp(self):
        self.css = gui.build_css().decode("utf-8")


class Tokens(LookCase):
    def test_every_token_of_the_shell_is_a_literal_here(self):
        html = SHELL.read_text(encoding="utf-8")
        for name, value in TOKENS.items():
            self.assertIn(value, html, f"{value} нет в оболочке — токен выдуман")
            self.assertIn(value, self.css, f"{name} не попал в CSS окна")

    def test_the_shell_type_sizes_are_reproduced(self):
        self.assertIn("13px", self.css)      # body font-size
        self.assertIn("11px", self.css)      # h2 секции и статус-строка
        self.assertIn("ui-monospace", self.css)
        self.assertIn("letter-spacing", self.css)   # h2: .08em

    def test_the_css_parses_for_gtk(self):
        """CSS с неподдерживаемым свойством GTK роняет молча — окно остаётся светлым."""
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gtk

        Gtk.CssProvider().load_from_data(gui.build_css())

    def test_no_palette_can_change_the_window(self):
        names = inspect.signature(gui.build_css).parameters
        self.assertEqual(names, {}, "build_css снова зависит от палитры")

    def test_both_palette_variants_yield_the_same_window(self):
        self.assertEqual(gui.build_css(), gui.build_css())
        for slug in palettes.VARIANTS:
            with self.subTest(palette=slug):
                self.assertEqual(gui.build_css().decode("utf-8"), self.css)


class Misuse(LookCase):
    def test_bad_input_is_marked_in_red_like_the_shell(self):
        """`.bad` — правый край статуса оболочки: красная рамка у поля."""
        self.assertIn(".bad", self.css)
        self.assertIn("entry.bad", self.css)

    def test_sections_are_divided_by_air_not_by_a_frame(self):
        """Оболочка разделяет секции отступом 16 px; карточек-рамок у неё нет."""
        self.assertIn("margin-top: 16px", self.css)
        self.assertNotIn(".card {", self.css)


if __name__ == "__main__":
    unittest.main()
