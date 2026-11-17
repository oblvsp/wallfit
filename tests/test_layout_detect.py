"""Без ответа xrandr полотно выдумывать нельзя: прежний фолбэк знал две панели."""

import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import engine
from wallgen_app.engine import Layout


class NoXrandr(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, engine.subprocess, "run", engine.subprocess.run)

    def patch(self, behavior):
        engine.subprocess.run = behavior

    def test_missing_binary(self):
        def boom(*a, **kw):
            raise OSError("no such file")

        self.patch(boom)
        with self.assertRaises(ValueError) as ctx:
            Layout.detect()
        self.assertIn("xrandr", str(ctx.exception))

    def test_timeout(self):
        def boom(*a, **kw):
            raise subprocess.TimeoutExpired(cmd="xrandr", timeout=5)

        self.patch(boom)
        with self.assertRaises(ValueError):
            Layout.detect()

    def test_empty_output(self):
        self.patch(lambda *a, **kw: type("R", (), {"stdout": ""}))
        with self.assertRaises(ValueError) as ctx:
            Layout.detect()
        self.assertIn("xrandr", str(ctx.exception))

    def test_no_invented_desk(self):
        """Старый фолбэк рисовал 2944x1280 на столе 4224x1280 — его больше нет."""
        self.assertFalse(hasattr(Layout, "default"))


if __name__ == "__main__":
    unittest.main()
