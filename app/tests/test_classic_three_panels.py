"""Демосцена обязана видеть все панели, а не «левую и правую»."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import classic, wallfit

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"


def desk():
    import json
    return wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))


class GeometryPanels(unittest.TestCase):
    def setUp(self):
        self.geo = classic.Geometry.from_desk(desk())
        self.panels = desk().panels

    def test_one_geometry_entry_per_panel(self):
        self.assertEqual(len(self.geo.panels), 3)

    def test_panel_rects_equal_engine_canvas_rects(self):
        for i, p in enumerate(self.panels):
            g = self.geo.panels[i]
            self.assertEqual((g.x, g.y, g.w, g.h), tuple(p.canvas))

    def test_step_is_a_panel_rule_not_a_pair_rule(self):
        for i, p in enumerate(self.panels):
            self.assertIn(self.geo.panels[i].step, (6, 8))
            self.assertEqual(self.geo.panels[i].step, 6 if p.canvas[2] >= p.canvas[3] else 8)

    def test_low_buffers_differ_per_panel(self):
        lows = [self.geo.low(i) for i in range(3)]
        self.assertEqual(len(set(lows)), 3, "низкие буферы совпали — панели слились в две")

    def test_bbox_of_panels_is_the_canvas(self):
        g = self.geo
        right = max(p.x + p.w for p in g.panels)
        bottom = max(p.y + p.h for p in g.panels)
        self.assertLessEqual(right, g.canvas_w)
        self.assertLessEqual(bottom, g.canvas_h)
        self.assertEqual((right, bottom), (g.canvas_w, g.canvas_h))

    def test_panels_do_not_overlap(self):
        for i in range(3):
            for j in range(i + 1, 3):
                a, b = self.geo.panels[i], self.geo.panels[j]
                overlap = max(0, min(a.x + a.w, b.x + b.w) - max(a.x, b.x)) * \
                          max(0, min(a.y + a.h, b.y + b.h) - max(a.y, b.y))
                self.assertEqual(overlap, 0, f"панели {i} и {j} пересекаются на {overlap} px")


class ComposeThree(unittest.TestCase):
    def test_three_tiles_land_on_three_places(self):
        d = desk()
        geo = classic.Geometry.from_desk(d)
        tiles = [classic.TECH["copper_sky"](*geo.low(i), 7, i, classic.SYNTH, geo)
                 for i in range(3)]
        im = classic.compose(tiles, geo, scanlines=False)
        self.assertEqual(im.size, (geo.canvas_w, geo.canvas_h))
        seen = [im.crop((p.x, p.y, p.x + p.w, p.y + p.h)).tobytes() for p in geo.panels]
        self.assertEqual(len(set(seen)), 3, "вырезанные панели байтово совпали")
