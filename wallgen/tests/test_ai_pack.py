"""Посадка: доля кропа на замеренных кадрах, отказ на чужой пропорции, порядок панелей."""

import sys
import unittest
import unittest.mock
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_slicer import EnvCase  # noqa: E402
from wallgen_app import ai, service, wallfit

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



BG = (12, 12, 14)
PANELS = [panel("DP-5", 0, 269, 1024, 1280), panel("DP-2", 1024, 469, 1920, 1080),
          panel("HDMI-0", 2944, 0, 1080, 1920)]
COLORS = {"L": (200, 30, 30), "C": (30, 200, 30), "R": (30, 30, 200)}
SIZES = {"L": (1824, 2272), "C": (2720, 1536), "R": (1152, 2048)}


def jpg(tmp, name, w, h, color):
    path = tmp / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with Image.new("RGB", (w, h), color) as im:
        im.save(path, "JPEG", quality=95)
    return path


class Compose(EnvCase):
    def setUp(self):
        super().setUp()
        self.desk = desk(PANELS)
        self.scenes = {p: jpg(self.tmp, f"f01{p}.jpg", *SIZES[p], COLORS[p])
                       for p in ("L", "C", "R")}

    def compose(self, **kw):
        return ai.compose_scene(self.cfg, "t1", self.desk, self.scenes, "sun-disc-dawn", **kw)

    def test_canvas_is_exactly_the_desk(self):
        res = self.compose()
        with Image.open(res["path"]) as im:
            self.assertEqual(im.size, (4024, 1920))

    def test_every_panel_lands_where_the_desk_says(self):
        """Пиксели в центрах панелей ловят и перестановку, и неверную позицию, и масштаб."""
        res = self.compose()
        with Image.open(res["path"]) as im:
            spots = {"L": (512, 909), "C": (1984, 1009), "R": (3484, 960)}
            for key, (x, y) in spots.items():
                got = im.getpixel((x, y))
                self.assertTrue(all(abs(g - w) <= 3 for g, w in zip(got, COLORS[key])),
                                f"{key}: {got} вместо {COLORS[key]}")
            self.assertEqual(im.getpixel((5, 5)), BG)           # щель над левой панелью
            self.assertEqual(im.getpixel((1500, 100)), BG)      # щель над центральной

    def test_tags_say_ai_and_carry_no_style(self):
        res = self.compose()
        with Image.open(res["path"]) as im:
            self.assertEqual(im.info["wallgen.source"], "ai")
            self.assertEqual(im.info["wallgen.batch"], "t1")
            self.assertEqual(im.info["wallgen.slug"], "sun-disc-dawn")
            self.assertEqual(im.info["wallgen.panel"], "L,C,R")
            self.assertEqual(im.info["wallgen.canvas"], "4024x1920")
            self.assertNotIn("wallgen.style", im.info)

    def test_name_is_stable_and_lands_in_the_sliced_folder(self):
        first, second = self.compose()["path"], self.compose()["path"]
        self.assertEqual(first, second)
        self.assertEqual(Path(first).parent, self.cfg.sliced_path)
        self.assertRegex(Path(first).name, r"^ai-t1-f01-sun-disc-dawn-[0-9a-f]{8}\.png$")

    def test_library_shows_it_and_prune_leaves_it_alone(self):
        """Полотно в `sliced/` переживает чистку: этот каталог не входит в `mode_paths`."""
        self.compose()
        self.assertEqual([i.kind for i in service.library(self.cfg)
                          if i.title == "ai-t1-f01-sun-disc-dawn"], ["sliced"])
        self.assertEqual(service.prune(self.cfg, keep=0), [])

    def test_dry_run_writes_nothing(self):
        res = self.compose(dry=True)
        self.assertTrue(res["dry"])
        self.assertFalse(Path(res["path"]).exists())
        self.assertFalse(self.cfg.sliced_path.is_dir() and
                         list(self.cfg.sliced_path.glob("*.png")))

    def test_a_missing_panel_refuses_the_scene(self):
        with self.assertRaises(ai.AiGeometryError):
            ai.compose_scene(self.cfg, "t1", self.desk,
                             {k: v for k, v in self.scenes.items() if k != "C"}, "s")

    def test_wrong_ratio_panel_refuses_the_scene(self):
        scenes = dict(self.scenes, C=jpg(self.tmp, "kwadrat.jpg", 1000, 1000, (0, 0, 0)))
        with self.assertRaises(ai.AiGeometryError):
            ai.compose_scene(self.cfg, "t1", self.desk, scenes, "s", max_crop=5.0)

if __name__ == "__main__":
    unittest.main()
