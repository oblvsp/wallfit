"""Отказ по геометрии: одна строка объяснения и ненулевой код, без трейсбека."""

import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import cli, service
from wallgen_app.engine import DeskGeometryError


class CliRefusal(unittest.TestCase):
    def fail(self, *a, **kw):
        raise DeskGeometryError("top_mm: верх панели измерен не у всех мониторов")

    def setUp(self):
        self.addCleanup(setattr, service, "tick", service.tick)
        service.tick = self.fail
        self.err = io.StringIO()

    def run_cli(self, argv):
        with contextlib.redirect_stderr(self.err):
            return cli.main(argv)

    def test_tick_refusal_returns_nonzero(self):
        self.assertEqual(self.run_cli(["tick"]), 1)

    def test_message_names_the_setting(self):
        self.run_cli(["tick"])
        text = self.err.getvalue()
        self.assertIn("ошибка:", text)
        self.assertIn("top_mm", text)
        self.assertNotIn("Traceback", text)


if __name__ == "__main__":
    unittest.main()
