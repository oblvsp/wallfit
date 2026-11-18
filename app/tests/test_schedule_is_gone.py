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
