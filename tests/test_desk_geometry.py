"""Стол в миллиметрах: измеренные верха панелей важнее строк канвы."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import engine
from wallgen_app.engine import Layout, Monitor, desk_geometry

# Живой стол 17.11.2026: портретный Acer слева, Dell в середине, LG справа.
# Верха панелей измерены линейкой вниз от самой высокой кромки.
XRANDR = """Monitors: 3
 0: +*DP-2 1920/598x1080/336+1024+200  DP-2
 1: +HDMI-0 1024/338x1280/270+0+0  HDMI-0
 2: +DP-5 1280/376x1024/301+2944+197  DP-5
"""
BEZELS = {"HDMI-0": 20.0, "DP-2": 5.0, "DP-5": 7.0}
TOPS = {"HDMI-0": 0.0, "DP-2": 4.98, "DP-5": 88.639}


def live_layout(tops=TOPS, bezels=BEZELS):
    def mon(name, x, y, w, h, mm_w, mm_h):
        return Monitor(name, x, y, w, h, mm_w, mm_h, bezels[name], tops.get(name))

    return Layout(
        4224,
        1280,
        (
            mon("HDMI-0", 0, 0, 1024, 1280, 270, 338),
            mon("DP-2", 1024, 200, 1920, 1080, 598, 336),
            mon("DP-5", 2944, 197, 1280, 1024, 376, 301),
        ),
        bezels,
        dict(tops),
    )


class Measured(unittest.TestCase):
    def test_measured_tops_give_the_measured_desk(self):
        desk = desk_geometry(live_layout())
        self.assertAlmostEqual(desk.width_mm, 1281.0, places=9)
        self.assertAlmostEqual(desk.height_mm, 389.639, places=9)
        by_name = {p.monitor.name: p for p in desk.panels}
        self.assertAlmostEqual(by_name["HDMI-0"].top_mm, 0.0, places=9)
        self.assertAlmostEqual(by_name["DP-2"].top_mm, 4.98, places=9)
        self.assertAlmostEqual(by_name["DP-5"].top_mm, 88.639, places=9)
        self.assertAlmostEqual(by_name["HDMI-0"].left_mm, 20.0, places=9)
        self.assertAlmostEqual(by_name["DP-2"].left_mm, 315.0, places=9)
        self.assertAlmostEqual(by_name["DP-5"].left_mm, 925.0, places=9)

    def test_datum_does_not_matter(self):
        """Верха мерятся от произвольной кромки: сдвиг всех не меняет стол."""
        shifted = {name: value + 137.5 for name, value in TOPS.items()}
        a = desk_geometry(live_layout(shifted))
        b = desk_geometry(live_layout())
        self.assertAlmostEqual(a.height_mm, b.height_mm, places=9)
        self.assertAlmostEqual(a.width_mm, b.width_mm, places=9)
        for one, other in zip(a.panels, b.panels):
            self.assertAlmostEqual(one.top_mm, other.top_mm, places=9)
            self.assertAlmostEqual(one.left_mm, other.left_mm, places=9)

    def test_derived_geometry_survives_without_tops(self):
        """Без измерений прежнее поведение остаётся прежним."""
        desk = desk_geometry(live_layout(tops={}))
        self.assertAlmostEqual(desk.height_mm, 353.0203125, places=9)
        by_name = {p.monitor.name: p for p in desk.panels}
        self.assertAlmostEqual(by_name["DP-2"].top_mm, 2.0, places=9)
        self.assertAlmostEqual(by_name["DP-5"].top_mm, 52.0203125, places=9)


class Refusals(unittest.TestCase):
    def test_partial_map_names_the_missing_monitors(self):
        partial = {name: value for name, value in TOPS.items() if name != "DP-5"}
        with self.assertRaises(ValueError) as ctx:
            desk_geometry(live_layout(partial))
        text = str(ctx.exception)
        self.assertIn("2 из 3", text)
        self.assertIn("DP-5", text)
        self.assertIn("top_mm", text)

    def test_stale_name_is_not_a_measurement(self):
        """Имя снятого монитора в конфиге не засчитывается за замер."""
        tops = {"HDMI-0": 0.0, "DP-2": 4.98, "DP-9": 12.0}
        with self.assertRaises(ValueError) as ctx:
            desk_geometry(live_layout(tops))
        self.assertIn("2 из 3", str(ctx.exception))

    def test_huge_span_is_refused(self):
        with self.assertRaises(ValueError) as ctx:
            desk_geometry(live_layout({"HDMI-0": 0.0, "DP-2": 4.98, "DP-5": 90_000.0}))
        self.assertIn("10000", str(ctx.exception))

    def test_infinite_top_is_refused(self):
        with self.assertRaises(ValueError):
            desk_geometry(live_layout({"HDMI-0": 0.0, "DP-2": float("inf"), "DP-5": 1.0}))

    def test_nan_top_is_refused(self):
        with self.assertRaises(ValueError):
            desk_geometry(live_layout({"HDMI-0": 0.0, "DP-2": float("nan"), "DP-5": 1.0}))


class DetectWiring(unittest.TestCase):
    def setUp(self):
        self.addCleanup(setattr, engine.subprocess, "run", engine.subprocess.run)
        engine.subprocess.run = lambda *a, **kw: type(
            "R", (), {"stdout": XRANDR, "returncode": 0}
        )()

    def test_tops_reach_monitors_by_name(self):
        layout = Layout.detect(BEZELS, dict(TOPS, **{"DP-9": 42.0}))
        self.assertEqual(
            {m.name: m.top_mm for m in layout.monitors}, TOPS
        )
        self.assertAlmostEqual(desk_geometry(layout).height_mm, 389.639, places=9)

    def test_absent_tops_leave_monitors_unmeasured(self):
        layout = Layout.detect(BEZELS)
        self.assertEqual([m.top_mm for m in layout.monitors], [None, None, None])


class Budget(unittest.TestCase):
    def test_raster_grows_with_the_desk(self):
        layout = live_layout()
        desk = desk_geometry(layout)
        q = engine.desk_scale(desk, layout)
        self.assertAlmostEqual(q, 3.7926, places=3)
        self.assertEqual(round(desk.height_mm * q), 1478)


if __name__ == "__main__":
    unittest.main()
