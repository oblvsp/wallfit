"""Поля «wallai» переживают перезапуск окна.

Заглушка без сохранения — это не заглушка, а поле, из которого всё забывается при
каждом запуске. Здесь проверяются три границы: конфиг -> виджеты при сборке окна,
виджеты -> `cfg` при наборе текста и `cfg` -> файл только по «enter» / уходу фокуса.
Живой конфиг `~/.config/wallgen-app/config.json` в тестах не трогается: запись
перенаправляется в песочницу.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.test_window_sizing import _walk  # noqa: E402

FIELDS = ("ai_provider", "ai_model", "ai_prompt", "ai_size")
TYPED = {
    "ai_provider": "ollama",
    "ai_model": "sd-turbo",
    "ai_prompt": "горизонт в тумане",
    "ai_size": "4024x1920",
}


class AiFieldsTest(unittest.TestCase):
    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        from wallgen_app import gui, settings  # сначала gui: он зовёт require_version("3.0")
        from gi.repository import Gdk, Gio, Gtk

        self.Gdk, self.Gtk, self.Gio, self.settings = Gdk, Gtk, Gio, settings
        self._dir, self._path = settings.CONFIG_DIR, settings.CONFIG_PATH
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings.CONFIG_DIR = Path(tmp.name) / "config"
        settings.CONFIG_PATH = settings.CONFIG_DIR / "config.json"
        self.addCleanup(self._restore_paths)
        self.gui = gui

    def _restore_paths(self):
        self.settings.CONFIG_DIR = self._dir
        self.settings.CONFIG_PATH = self._path

    def write_config(self, values):
        settings = self.settings
        settings.CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        settings.CONFIG_PATH.write_text(
            json.dumps({"version": 3, **values}, ensure_ascii=False), encoding="utf-8"
        )

    def make_window(self):
        AiFieldsTest.seq += 1
        holder = {}
        app = self.Gtk.Application(
            application_id=f"ru.wallgen.test.ai{AiFieldsTest.seq}",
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

    def entries(self, win):
        return {name: getattr(win, f"{name}_entry") for name in FIELDS}

    # --------------------------------------------------------- конфиг -> окно

    def test_saved_values_are_read_back_into_the_fields(self):
        self.write_config(TYPED)
        win = self.make_window()
        for name, entry in self.entries(win).items():
            with self.subTest(field=name):
                self.assertEqual(entry.get_text(), TYPED[name])

    def test_an_empty_config_leaves_the_fields_empty(self):
        self.write_config({})
        win = self.make_window()
        for name, entry in self.entries(win).items():
            with self.subTest(field=name):
                self.assertEqual(entry.get_text(), "")

    # ------------------------------------------------------------ набор текста

    def test_typing_lands_in_the_config_object(self):
        win = self.make_window()
        for name, value in TYPED.items():
            self.entries(win)[name].set_text(value)
        for name in FIELDS:
            with self.subTest(field=name):
                self.assertEqual(getattr(win.cfg, name), TYPED[name])

    def test_typing_alone_does_not_rewrite_the_file(self):
        """Файл конфига — не журнал нажатий: запись только по «enter» и уходу фокуса."""
        self.write_config({})
        win = self.make_window()
        before = self.settings.CONFIG_PATH.read_text(encoding="utf-8")
        self.entries(win)["ai_prompt"].set_text("первая строка")
        self.entries(win)["ai_prompt"].set_text("вторая строка")
        self.assertEqual(self.settings.CONFIG_PATH.read_text(encoding="utf-8"), before)

    # ----------------------------------------------------------------- запись

    def test_enter_writes_the_fields_to_disk(self):
        win = self.make_window()
        for name, value in TYPED.items():
            entry = self.entries(win)[name]
            entry.set_text(value)
        self.entries(win)["ai_prompt"].emit("activate")
        saved = json.loads(self.settings.CONFIG_PATH.read_text(encoding="utf-8"))
        for name in FIELDS:
            with self.subTest(field=name):
                self.assertEqual(saved[name], TYPED[name])

    def test_losing_focus_writes_the_fields_to_disk(self):
        """Кнопки «сохранить» у этой секции нет: уход фокуса — второй способ записать."""
        win = self.make_window()
        self.entries(win)["ai_provider"].set_text("ollama")
        leave = self.Gdk.Event.new(self.Gdk.EventType.FOCUS_CHANGE)
        self.entries(win)["ai_provider"].emit("focus-out-event", leave)
        saved = json.loads(self.settings.CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(saved["ai_provider"], "ollama")

    # ------------------------------------------------------------- честность

    def test_the_stub_says_the_fields_are_saved_and_the_backend_is_absent(self):
        win = self.make_window()
        page = win.pages.get_child_by_name("wallai")
        texts = " ".join(w.get_text() for w in _walk(page, self.Gtk)
                         if isinstance(w, self.Gtk.Label) and w.get_text()).lower()
        self.assertIn("сохраня", texts, "заглушка не говорит, что поля сохраняются")
        self.assertIn("не подключ", texts, "заглушка обещает генерацию, которой нет")


if __name__ == "__main__":
    unittest.main()
