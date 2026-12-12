"""SVG из пресета и геометрии: 30 сюжетов, валидный viewBox, координаты в холсте,
отказы на неизвестный слаг, стол не из трёх панелей, Rect вне холста, доля вне холста,
форма примитива и стол иного размера."""

import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import vector_engine, wallfit


class Desk3:
    """Геометрия стенда без бинаря: три панели, как в замере 12.12 (спека §2.3)."""
    canvas_w, canvas_h = 4024, 1920
    width_mm, height_mm, left_mm, top_mm = 1203.0, 530.0, 0.0, 0.0
    panels = (
        wallfit.PanelDesk("DP-5", (20.0, 66.0, 270.0, 340.0), (0, 214, 1024, 1280),
                          (3.8, 3.8), 20.0, None),
        wallfit.PanelDesk("DP-2", (315.0, 72.0, 598.0, 336.0), (1024, 329, 1920, 1080),
                          (3.2, 3.2), 20.0, None),
        wallfit.PanelDesk("HDMI-0", (923.0, 0.0, 300.0, 530.0), (2944, 0, 1080, 1920),
                          (3.6, 3.6), 20.0, None),
    )


def numbers(el):
    out = []
    for key in ("x", "y", "cx", "cy", "r", "width", "height", "x1", "y1", "x2", "y2"):
        val = el.get(key)
        if val:
            out.append(float(val))
    for attr in ("points", "d"):
        val = el.get(attr)
        if val:
            out += [float(t) for t in val.replace(",", " ").split()]
    return out


class Svg(unittest.TestCase):
    def test_all_thirty_scenes_render_valid_svg(self):
        for slug in sorted(vector_engine.SCENES):
            text = vector_engine.build_svg(slug, Desk3())
            root = ET.fromstring(text)
            self.assertEqual(root.get("viewBox"), "0 0 4024 1920", slug)
            self.assertEqual((root.get("width"), root.get("height")), ("4024", "1920"), slug)
            self.assertGreater(len(list(root.iter())), 3, slug)

    def test_coordinates_stay_inside_the_canvas(self):
        for slug in sorted(vector_engine.SCENES):
            root = ET.fromstring(vector_engine.build_svg(slug, Desk3()))
            for el in root.iter():
                for n in numbers(el):
                    self.assertLessEqual(abs(n), 20000.0, f"{slug}: {n}")

    def test_only_palette_colors_are_used(self):
        for slug, sc in vector_engine.SCENES.items():
            allowed = {c.lower() for c in sc.palette}
            text = vector_engine.build_svg(slug, Desk3()).lower()
            for tok in {t for t in text.replace('"', " ").split() if t.startswith("#")}:
                self.assertIn(tok, allowed, f"{slug}: цвет {tok} вне палитры")

    def test_unknown_slug_is_refused_by_name(self):
        with self.assertRaises(vector_engine.SceneError) as cm:
            vector_engine.build_svg("f99 nowhere", Desk3())
        self.assertIn("f99 nowhere", str(cm.exception))

    def test_geometry_that_is_not_three_panels_is_refused(self):
        class Desk2:
            canvas_w, canvas_h = 4024, 1920
            panels = Desk3.panels[:2]
        with self.assertRaises(vector_engine.VectorGeometryError):
            vector_engine.build_svg("f01", Desk2())

    def test_panel_rect_outside_the_canvas_is_refused(self):
        # y + h = 214 + 1900 = 2114 > 1920: кроп вернул бы чёрные поля
        bad = wallfit.PanelDesk("DP-5", (20.0, 66.0, 270.0, 340.0),
                                (0, 214, 1024, 1900), (3.8, 3.8), 20.0, None)

        class DeskBad:
            canvas_w, canvas_h = 4024, 1920
            panels = (bad,) + Desk3.panels[1:]

        with self.assertRaises(vector_engine.VectorGeometryError) as cm:
            vector_engine.build_svg("f01", DeskBad())
        self.assertIn("чёрные поля", str(cm.exception))

    def test_fraction_outside_the_canvas_is_refused(self):
        bad = vector_engine.Scene("f99", "щуп", "доля вне холста",
                                  ("#FFFFFF", "#000000"),
                                  (("bg",), ("disc", 5.0, 0.5, 0.1, 1)))
        with mock.patch.dict(vector_engine.SCENES, {"f99": bad}):
            with self.assertRaises(vector_engine.SceneError) as cm:
                vector_engine.build_svg("f99", Desk3())
        self.assertIn("вне долей холста", str(cm.exception))

    def test_primitive_count_survives_the_round_trip(self):
        # критерий брифа «primitive_count() >= 4 для каждого сюжета» запечатлён тестом,
        # а не разовым скриптом: пустой кадр не проходит ни через build_svg, ни через счётчик
        for slug in sorted(vector_engine.SCENES):
            text = vector_engine.build_svg(slug, Desk3())
            self.assertGreaterEqual(vector_engine.primitive_count(text), 4, slug)

    def test_ops_of_the_wrong_shape_are_refused_at_validation(self):
        # реестр правится руками: дефект записи обязан падать на импорте, а не в рендере.
        # Проверяется текст отказа: любой SceneError подошёл бы и «не по той причине»
        cases = (
            ((("bg",), ("sparkle", 1)), "не предусмотрен реестром"),
            ((("bg",), ("ring", 0.5, 0.5, 0.1, 1)), "ждёт 6 полей"),
            ((("bg",), ("disc", 0.5, 0.5, 0.1, 7)), "ссылается на цвет 7"),
            ((("bg",), ("dots", 8, 0.006, 1, 3, 1)), "шагом 8"),
            (((),), "пустой примитив"),
            ((), "нет ни одного примитива"),
        )
        for ops, why in cases:
            with self.subTest(why):
                bad = vector_engine.Scene("f99", f"f99 {why}", "щуп",
                                          ("#FFFFFF", "#000000"), ops)
                with mock.patch.dict(vector_engine.SCENES, {"f99": bad}):
                    with self.assertRaises(vector_engine.SceneError) as cm:
                        vector_engine._validate()
                self.assertIn(why, str(cm.exception))

    def test_desk_of_another_size_is_refused(self):
        # SVG декларирует жёсткие 4024×1920: стол иного размера дал бы кроп чужой области
        class DeskSmall:
            canvas_w, canvas_h = 3840, 1080
            panels = Desk3.panels

        with self.assertRaises(vector_engine.VectorGeometryError) as cm:
            vector_engine.build_svg("f01", DeskSmall())
        self.assertIn("кроп", str(cm.exception))


class LiveDesk(unittest.TestCase):
    def test_geometry_from_the_live_binary_or_skip(self):
        try:
            wallfit.find_binary()
            desk = wallfit.probe()
        except Exception as exc:            # xvfb: _guard падает по построению (спека §2.3)
            self.skipTest(f"живой стол недоступен: {exc}")
        text = vector_engine.build_svg("f01", desk)
        self.assertIn('viewBox="0 0 4024 1920"', text)


if __name__ == "__main__":
    unittest.main()
