"""Конфиг должен доходить до рендера: рамки и верха читаются из него."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import engine, service
from wallgen_app.settings import Config

XRANDR = """Monitors: 3
 0: +*DP-2 1920/598x1080/336+1024+200  DP-2
 1: +HDMI-0 1024/338x1280/270+0+0  HDMI-0
 2: +DP-5 1280/376x1024/301+2944+197  DP-5
"""
BEZELS = {"HDMI-0": 20.0, "DP-2": 5.0, "DP-5": 7.0}
TOPS = {"HDMI-0": 0.0, "DP-2": 4.98, "DP-5": 88.639}


class Xrandr(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, engine.subprocess, "run", engine.subprocess.run)
        engine.subprocess.run = lambda *a, **kw: type(
            "R", (), {"stdout": XRANDR, "returncode": 0}
        )()
        tmp = tempfile.TemporaryDirectory(prefix="wallgen-test-")
        self.addCleanup(tmp.cleanup)
        self.cfg = Config(wall_dir=tmp.name, bezels=dict(BEZELS), top_mm=dict(TOPS))


class LayoutFor(Xrandr):
    def test_tops_and_bezels_reach_the_layout(self):
        layout = service.layout_for(self.cfg)
        self.assertEqual(layout.tops, TOPS)
        self.assertEqual(layout.bezels, BEZELS)
        self.assertEqual({m.name: m.top_mm for m in layout.monitors}, TOPS)

    def test_desk_of_the_live_config_is_the_measured_one(self):
        desk = engine.desk_geometry(service.layout_for(self.cfg))
        self.assertAlmostEqual(desk.height_mm, 389.639, places=9)


class GenerateTakesConfig(Xrandr):
    def test_generate_without_explicit_layout(self):
        """`generate` без явного полотна обязан взять его из конфига."""
        seen = {}

        class Stop(Exception):
            pass

        def spy(style, seed, out_path, layout=None, comfort=True):
            seen["layout"] = layout
            raise Stop

        self.addCleanup(setattr, service, "render", service.render)
        service.render = spy
        with self.assertRaises(Stop):
            service.generate(self.cfg, "dune", seed=1)
        layout = seen["layout"]
        self.assertIsNotNone(layout, "генерация осталась без полотна из конфига")
        self.assertEqual(layout.tops, TOPS)
        self.assertEqual(layout.bezels, BEZELS)


if __name__ == "__main__":
    unittest.main()
