"""Расписания не должно остаться в интерфейсе; на всё дерево пакетом — задача 6."""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

GUI = Path(__file__).resolve().parents[1] / "wallgen_app" / "gui.py"
FORBIDDEN = re.compile(r"schedule|interval|autostart|legacy_active|INTERVALS", re.IGNORECASE)


class GuiWords(unittest.TestCase):
    def test_gui_has_no_schedule_words(self):
        hits = [f"{n}: {line.strip()}"
                for n, line in enumerate(GUI.read_text(encoding="utf-8").splitlines(), 1)
                if FORBIDDEN.search(line)]
        self.assertEqual(hits, [], "в gui остались пути к таймеру:\n" + "\n".join(hits))


class RefreshStatus(unittest.TestCase):
    def test_refresh_status_does_not_ask_systemd(self):
        src = GUI.read_text(encoding="utf-8")
        body = src[src.index("def refresh_status"):]
        body = body[:body.index("\n    def ") + 1] if "\n    def " in body[len("def refresh_status"):] else body
        self.assertNotIn("schedule_status", body)
        self.assertNotIn("legacy_active", body)
        self.assertIn("state.last_tick", body, "строка про последний пуск обязана остаться")


class PackageWords(unittest.TestCase):
    PKG = Path(__file__).resolve().parents[1] / "wallgen_app"

    def test_no_schedule_words_in_the_package(self):
        hits = []
        for path in sorted(self.PKG.glob("*.py")):
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if FORBIDDEN.search(line):
                    hits.append(f"{path.name}:{n}: {line.strip()[:90]}")
        self.assertEqual(hits, [])


class Parser(unittest.TestCase):
    def test_help_has_no_schedule_or_migrate(self):
        import contextlib, io
        from wallgen_app import cli
        buf = io.StringIO()
        with contextlib.suppress(SystemExit), contextlib.redirect_stdout(buf):
            cli.main(["--help"])
        text = buf.getvalue()
        self.assertNotIn("schedule", text)
        self.assertNotIn("migrate-legacy", text)
        self.assertIn("tick", text)          # ручная команда остаётся (рашинг §5)


class Fields(unittest.TestCase):
    def test_config_and_state_fields(self):
        import dataclasses
        from wallgen_app import settings
        cfg = {f.name for f in dataclasses.fields(settings.Config)}
        self.assertNotIn("interval_minutes", cfg)
        self.assertNotIn("schedule_enabled", cfg)
        state = {f.name for f in dataclasses.fields(settings.State)}
        self.assertIn("last_tick", state)         # ручная смена обязана помнить пуск
        self.assertNotIn("legacy_migrated", state)  # мёртвое поле (см. шаг 3)
