"""Просьба 1 рецензии 30.11 (§5, §10.1): виджеты не печатают абсолютный путь.

Репо публично: домашний путь автора не должен появляться ни в байте исходника,
ни в пикселе снимка. Метрика ряда `outside` снималась с кадра до закраски полосы,
а наружу уходил кадр после — расхождение −54/−46 px на 14 рядах (§4). Правка
дизайна: поля «фото»/«папка» и строка `#saveNote` печатают `~`-форму, прибор
замеряет ровно те пиксели, которые опубликованы.

Красные до правки: `deskview.display_path` и `deskview.slice_note` не существуют,
`settings.pictures_dir` не существует, placeholder'ы `gui.py` склеивают домашний
путь (замер 30.11: домашний путь с именем личной папки читается в 14 из 14 сырых
кадров).
"""

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import deskview, settings  # noqa: E402


class DisplayPath(unittest.TestCase):
    def test_home_prefix_becomes_tilde(self):
        got = deskview.display_path(str(Path.home()) + "/Документы/wallfit")
        self.assertEqual(got, "~/Документы/wallfit")

    def test_foreign_path_is_untouched(self):
        self.assertEqual(deskview.display_path("/tmp/wallgen-sandbox/a.png"),
                         "/tmp/wallgen-sandbox/a.png")

    def test_the_tilde_form_expands_back(self):
        src = Path.home() / "Кадр.png"
        self.assertEqual(Path(deskview.display_path(str(src))).expanduser(), src)


class SliceNote(unittest.TestCase):
    def test_the_note_names_the_target_in_tilde_form(self):
        target = str(Path.home() / "pictures-subdir" / "WallGen" / "sliced")
        got = deskview.slice_note("1150×735", "cover.png", target)
        self.assertEqual(got, "PNG 1150×735 · cover.png → ~/pictures-subdir/WallGen/sliced")


class PicturesDir(unittest.TestCase):
    def test_settings_exposes_the_pictures_dir(self):
        d = settings.pictures_dir()
        self.assertTrue(d.is_absolute(), f"не абсолютный путь: {d}")

    def test_the_source_carries_no_locale_folder_literal(self):
        """Локализованное имя XDG-папки в дереве — предмет guard'а (§14.1):
        код обязан получать его на лету, а не литералом."""
        for rel in ("wallgen_app/settings.py", "wallgen_app/gui.py"):
            src = (Path(__file__).resolve().parents[1] / rel).read_text(encoding="utf-8")
            self.assertNotIn(("Из" + "ображения"), src, f"литерал имени папки в {rel}")


class WidgetWiring(unittest.TestCase):
    """gui.py обязан звать helper'ы, а не склеивать `Path.home()` руками."""

    SRC = (Path(__file__).resolve().parents[1] / "wallgen_app" / "gui.py").read_text(
        encoding="utf-8")

    def test_placeholders_are_built_through_helpers(self):
        self.assertNotIn("set_placeholder_text(str(Path.home()", self.SRC,
                         "placeholder поля всё ещё печатает домашний путь")

    def test_the_note_and_entries_go_through_display_path(self):
        self.assertIn("deskview.slice_note(", self.SRC,
                      "строка заметки по-прежнему склеивает cfg.sliced_path напрямую")
        self.assertIn("deskview.display_path(", self.SRC,
                      "виджеты не переводятся в ~-форму")


if __name__ == "__main__":
    unittest.main()
