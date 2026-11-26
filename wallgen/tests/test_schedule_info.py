"""Строка состояния на странице расписания собирается без KeyError."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app.gui import _schedule_info_text
from wallgen_app.settings import Config

SCH = {
    "unit": "wallgen-rotate.timer",
    "state": "active",
    "active": True,
    "next_run": "Mon 2026-11-17 18:00:00 UTC",
}


class ScheduleInfo(unittest.TestCase):
    def test_unmeasured_tops_is_said_in_words(self):
        text = _schedule_info_text(SCH, "ok", [], 0.0, Config())
        self.assertIn("верх панелей: не измерен", text)

    def test_measured_tops_and_frames_are_listed(self):
        cfg = Config()
        cfg.bezels = {"*": 5.0}
        cfg.top_mm = {"DP-2": 4.98, "HDMI-0": 0.0}
        text = _schedule_info_text(SCH, "ok", ["wallgen-verify.timer"], 1_760_000_000.0, cfg)
        self.assertIn("рамки: все мониторы 5 мм", text)
        self.assertIn("верх панелей: DP-2 4.98 мм, HDMI-0 0 мм", text)
        self.assertIn("старые таймеры: wallgen-verify.timer", text)
        self.assertIn("последний результат: ok", text)

    def test_no_placeholders_left_unsupplied(self):
        """Каждая строка шаблона печатается: в живом окне KeyError ронял страницу."""
        text = _schedule_info_text(SCH, None, [], 0.0, Config())
        for line in text.splitlines():
            self.assertNotIn("{", line)
        self.assertEqual(len(text.splitlines()), 8)


if __name__ == "__main__":
    unittest.main()
