"""Посадка: доля кропа на замеренных кадрах, отказ на чужой пропорции, порядок панелей."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import ai, wallfit

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"


def panel(name, x, y, w, h):
    return wallfit.PanelDesk(name=name, mm_rect=(float(x), float(y), float(w), float(h)),
                             canvas=(x, y, w, h), px_per_mm=(3.5, 3.5), bezel_mm=5.0,
                             top_mm=float(y))


def desk(panels, w=4024, h=1920):
    return wallfit.Desk(canvas_w=w, canvas_h=h, left_mm=20.0, top_mm=0.0, width_mm=1203.0,
                        height_mm=530.0, panels=tuple(panels), raw={})


class PanelFit(unittest.TestCase):
    def test_measured_frames_need_almost_no_crop(self):
        """Зонд 10.12: явное соотношение в тексте даёт ≤0.4 % кропа на каждой панели."""
        for name, tw, th, sw, sh in [("L", 1024, 1280, 1824, 2272),
                                     ("C", 1920, 1080, 2720, 1536),
                                     ("R", 1080, 1920, 1152, 2048)]:
            fit = ai.panel_fit(panel(name, 0, 0, tw, th), sw, sh)
            self.assertLessEqual(fit.crop_pct, 1.0, f"{name}: {fit.crop_pct} %")
            self.assertEqual(fit.target, (tw, th))

    def test_three_over_two_landscape_needs_a_real_crop(self):
        """Без текста про пропорцию чат даёт 2496×1664 — 15.6 % по высоте."""
        fit = ai.panel_fit(panel("C", 0, 0, 1920, 1080), 2496, 1664)
        self.assertAlmostEqual(fit.crop_pct, 15.63, delta=0.3)

    def test_a_square_frame_is_refused_as_wrong_ratio(self):
        with self.assertRaises(ai.AiGeometryError) as ctx:
            ai.panel_fit(panel("C", 0, 0, 1920, 1080), 1000, 1000)
        self.assertIn("кроп", str(ctx.exception))

    def test_position_and_source_are_reported(self):
        fit = ai.panel_fit(panel("DP-2", 1024, 329, 1920, 1080), 2720, 1536)
        self.assertEqual(fit.pos, (1024, 329))
        self.assertEqual(fit.src, (2720, 1536))

    def test_zero_size_never_divides(self):
        with self.assertRaises(ai.AiGeometryError):
            ai.panel_fit(panel("C", 0, 0, 1920, 1080), 0, 0)


class DeskOrder(unittest.TestCase):
    def test_panels_are_named_left_to_right_by_canvas_x(self):
        got = ai.ordered_panels(desk([panel("HDMI-0", 2944, 0, 1080, 1920),
                                      panel("DP-5", 0, 269, 1024, 1280),
                                      panel("DP-2", 1024, 469, 1920, 1080)]))
        self.assertEqual(list(got), ["L", "C", "R"])
        self.assertEqual([p.name for p in got.values()], ["DP-5", "DP-2", "HDMI-0"])

    def test_two_monitors_are_not_a_triptych(self):
        with self.assertRaises(ai.AiGeometryError):
            ai.ordered_panels(desk([panel("DP-5", 0, 0, 1024, 1280),
                                    panel("DP-2", 1024, 0, 1920, 1080)]))

    def test_sizes_come_from_the_desk_not_constants(self):
        self.assertEqual(ai.desk_sizes(desk([panel("HDMI-0", 2944, 0, 1080, 1920),
                                             panel("DP-5", 0, 269, 1024, 1280),
                                             panel("DP-2", 1024, 469, 1920, 1080)])),
                         {"L": (1024, 1280), "C": (1920, 1080), "R": (1080, 1920)})


if __name__ == "__main__":
    unittest.main()
