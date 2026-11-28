"""Геометрия стадии: стойка на экране рисуется по миллиметрам, а кадр режется по панелям.

Числа взяты не из головы, а из `tools/wallfit-desk.html` — оболочки, чьё решение
это окно повторяет: рельс `340px`, паддинг `34`, складка `max-width:1080px`,
`minmax(180px,1fr)` для полосы рельса. Тест читает эти литералы из файла, чтобы
код и первоисточник не разъезжались молча.
"""

import dataclasses
import json
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import deskview, wallfit

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"
SHELL = Path(__file__).resolve().parents[2] / "tools" / "wallfit-desk.html"


def live_desk() -> wallfit.Desk:
    return wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))


def panel(desk: wallfit.Desk, name: str) -> wallfit.PanelDesk:
    return next(p for p in desk.panels if p.name == name)


def move_canvas(desk: wallfit.Desk, name: str, canvas: tuple) -> wallfit.Desk:
    """Тот же стол, но у панели другой прямоугольник в полотне."""
    panels = tuple(
        dataclasses.replace(p, canvas=canvas) if p.name == name else p
        for p in desk.panels
    )
    return dataclasses.replace(desk, panels=panels)


class Scale(unittest.TestCase):
    def setUp(self):
        self.desk = live_desk()

    def test_padding_and_rail_literals_still_match_the_shell(self):
        html = SHELL.read_text(encoding="utf-8")
        self.assertIn("grid-template-columns:340px", html)
        self.assertIn("@media (max-width:1080px)", html)
        self.assertIn("minmax(180px,1fr)", html)
        self.assertIn("(W - 34) / d.width_mm", html)
        self.assertEqual(deskview.RAIL_W, 340)
        self.assertEqual(deskview.PAD, 34)
        self.assertEqual(deskview.FOLD_MAX_W, 1080)
        self.assertEqual(deskview.STAGE_MIN_H, 180)

    def test_the_binding_axis_gets_view_minus_padding(self):
        """Стол 1203 мм шириной в стадии 800 px: ширина = 800 - 34, а не больше."""
        view = deskview.fit_mm(self.desk, 800, 600)
        self.assertAlmostEqual(view.scale, (800 - 34) / 1203.0, places=9)
        self.assertAlmostEqual(self.desk.width_mm * view.scale, 800 - 34, places=6)

    def test_the_short_axis_never_overflows(self):
        view = deskview.fit_mm(self.desk, 800, 600)
        self.assertLessEqual(self.desk.height_mm * view.scale, 600 - 34 + 1e-6)

    def test_desk_is_centered_on_both_axes(self):
        view = deskview.fit_mm(self.desk, 800, 600)
        w = self.desk.width_mm * view.scale
        h = self.desk.height_mm * view.scale
        # левый край стола = ox + left_mm * scale; центр стадии требует ровно половины остатка
        left = view.ox + self.desk.left_mm * view.scale
        top = view.oy + self.desk.top_mm * view.scale
        self.assertAlmostEqual(left, (800 - w) / 2, places=6)
        self.assertAlmostEqual(top, (600 - h) / 2, places=6)

    def test_wide_shallow_view_binds_by_height(self):
        """Стадия плосче стола (1400x400 против 1203x530 мм): масштаб считает высота."""
        view = deskview.fit_mm(self.desk, 1400, 400)
        self.assertAlmostEqual(view.scale, (400 - 34) / 530.0, places=9)

    def test_zero_view_does_not_divide_by_zero(self):
        view = deskview.fit_mm(self.desk, 0, 0)
        self.assertGreaterEqual(view.scale, 0.0)
        self.assertTrue(view.scale * self.desk.width_mm <= 34)


class Panels(unittest.TestCase):
    def setUp(self):
        self.desk = live_desk()
        self.view = deskview.fit_mm(self.desk, 800, 600)
        self.boxes = {b.name: b for b in deskview.panel_boxes(self.desk, self.view)}

    def test_every_panel_of_the_desk_is_drawn(self):
        self.assertEqual(sorted(self.boxes), sorted(p.name for p in self.desk.panels))

    def test_boxes_come_from_mm_rect_not_from_canvas(self):
        """Сместим HDMI-0 на 1000 px в полотне: на стойке он не двигается.

        Иначе превью рисовало бы канву `xrandr`, а не физический стол — ровно та
        ошибка, из-за которой wallgen когда-то растягивал портрет по вертикали.
        """
        moved = move_canvas(self.desk, "HDMI-0", (3944, 0, 1080, 1920))
        box = deskview.panel_boxes(moved, self.view)
        again = {b.name: b for b in box}["HDMI-0"]
        self.assertEqual((again.x, again.y, again.w, again.h),
                         (self.boxes["HDMI-0"].x, self.boxes["HDMI-0"].y,
                          self.boxes["HDMI-0"].w, self.boxes["HDMI-0"].h))

    def test_crop_is_the_panel_slice_of_the_wallpaper(self):
        for name in ("DP-5", "DP-2", "HDMI-0"):
            self.assertEqual(self.boxes[name].crop, panel(self.desk, name).canvas)

    def test_portrait_panel_stays_portrait_on_screen(self):
        """HDMI-0 300x530 мм обязан быть выше, чем шире, независимо от 1080x1920 px."""
        box = self.boxes["HDMI-0"]
        self.assertGreater(box.h, box.w)

    def test_panel_positions_follow_mm_offsets(self):
        """Щель между DP-5 и DP-2 на экране = 25 мм в масштабе стадии."""
        left = self.boxes["DP-5"]
        mid = self.boxes["DP-2"]
        gap_mm = 315.0 - (20.0 + 270.0)
        self.assertAlmostEqual(mid.x - (left.x + left.w), gap_mm * self.view.scale, places=0)

    def test_box_is_the_glass_and_the_bezel_is_extra(self):
        """`mm_rect` — это стекло; рамка добавляется снаружи, а не вычитается.

        Так понимает цифры и оболочка: безель — то, что внутри габарита панелей
        экраном не занято (щель 25 мм, 4 мм сверху DP-2).
        """
        box = self.boxes["DP-5"]
        self.assertAlmostEqual(box.w, 270.0 * self.view.scale, places=1)
        self.assertAlmostEqual(box.h, 340.0 * self.view.scale, places=1)
        self.assertAlmostEqual(box.bezel, 20.0 * self.view.scale, places=1)

    def test_a_panel_with_no_frame_gets_no_bezel(self):
        bare = dataclasses.replace(panel(self.desk, "DP-2"), bezel_mm=0.0)
        box = deskview.panel_boxes(dataclasses.replace(self.desk, panels=(bare,)), self.view)[0]
        self.assertAlmostEqual(box.bezel, 0.0, places=9)

    def test_a_taller_top_sits_lower_on_the_stage(self):
        """Верха с линейки: у DP-2 верх 72 мм, у HDMI-0 0 — значит DP-2 ниже."""
        self.assertGreater(self.boxes["DP-2"].y, self.boxes["HDMI-0"].y)


class Fold(unittest.TestCase):
    def test_breakpoint_is_inclusive_like_the_css_media_rule(self):
        self.assertTrue(deskview.is_folded(1080))
        self.assertFalse(deskview.is_folded(1081))
        self.assertTrue(deskview.is_folded(1024))

    def test_rail_gets_the_shell_third(self):
        """Полоса рельса = `minmax(0,1fr)` из складки, а не половина.

        Половину требовал закреплённый внизу список обоев: в 299 px полосы при окне
        899 px на поля режима оставалось ~90 px (замер 28.11.2026). Правка п. 1
        унесла библиотеку в список шапки, и расхождение с оболочкой потеряло смысл.
        """
        self.assertEqual(deskview.rail_height(600), 200)
        self.assertEqual(deskview.rail_height(1080), 360)

    def test_rail_never_grows_past_its_third(self):
        """request в GTK = минимум: больше трети — и стадия перестанет тянуться."""
        for height in (0, 90, 540, 1280):
            self.assertLessEqual(deskview.rail_height(height) * 3, height)

    def test_a_folded_window_still_shrinks(self):
        """Сумма запросов меньше высоты — иначе окно нельзя уменьшить до своего минимума."""
        for height in (400, 620, 900):
            self.assertLess(deskview.rail_height(height) + deskview.STAGE_MIN_H, height)


class EdgesDefault(unittest.TestCase):
    """Правка владельца 28.11.2026, п. 8: по умолчанию кадр масштабируется ПО КРАЯМ стола.

    Критерий — тот же, что у самопроверки макета (checks «п. 8»): левый край DP-5
    попадает в нулевую колонку фотографии, правый край HDMI-0 — в её последнюю.
    Размеры 4812×2120, 2000×1500 и 3000×1000 — из прогонов макета, а не наугад.
    """

    def setUp(self):
        self.desk = live_desk()

    def _edges(self, crop, img_w):
        left = crop.src_rect(self.desk, panel(self.desk, "DP-5"))
        right = crop.src_rect(self.desk, panel(self.desk, "HDMI-0"))
        return left.x, right.x + right.w

    def test_the_outer_panels_land_on_the_photo_edges(self):
        crop = deskview.edges_view(self.desk, 4812, 2120)
        self.assertAlmostEqual(crop.mm_per_px, 0.25, places=12)
        x0, x1 = self._edges(crop, 4812)
        self.assertAlmostEqual(x0, 0.0, places=9)
        self.assertAlmostEqual(x1, 4812.0, places=6)

    def test_a_portrait_photo_keeps_the_left_edge_and_centers_the_height(self):
        crop = deskview.edges_view(self.desk, 2000, 1500)
        x0, x1 = self._edges(crop, 2000)
        self.assertAlmostEqual(x0, 0.0, places=9)
        self.assertAlmostEqual(x1, 2000.0, places=6)
        self.assertAlmostEqual(crop.y_px, (1500 - 530 / crop.mm_per_px) / 2, places=9)

    def test_an_ultrawide_photo_falls_back_to_cover(self):
        """Высоты сверхширокого кадра не хватает на 530 мм при масштабе по краям.

        Стол всё равно накрыт, но отказ приходит через `--allow-upscale`: 0,53 мм/px
        на самом плотном мониторе стола дают 2,01×. Это физика кадра, а не выбор
        кода — дефолт обязан накрывать стол, даже когда края не влезают.
        """
        crop = deskview.edges_view(self.desk, 3000, 1000)
        self.assertEqual(crop.mm_per_px,
                         deskview.fit_cover(self.desk, 3000, 1000).mm_per_px)
        self.assertEqual(deskview.uncovered(self.desk, crop, 3000, 1000), [])
        self.assertGreater(crop.mm_per_px * deskview.worst_px_per_mm(self.desk), 2.0)
        self.assertTrue(deskview.refuses(self.desk, crop, 3000, 1000))

    def test_empty_scale_field_means_edges_now(self):
        """Пустое поле = то же окно, что рисует стадия, иначе рецепт врёт картинке."""
        crop = deskview.crop_from_fields(self.desk, 4812, 2120)
        self.assertEqual(crop.mm_per_px, deskview.edges_view(self.desk, 4812, 2120).mm_per_px)
        self.assertAlmostEqual(crop.x_px, 0.0, places=9)

    def test_the_verdict_is_the_mockup_door(self):
        """Двери отказа — те же две, что `rcOf` в макете, с тем же числом."""
        html = SHELL.read_text(encoding="utf-8")
        self.assertIn("const MAX_UPSCALE = 2.0;", html)
        self.assertIn("function edgesView(img, d = desk())", html)
        self.assertEqual(deskview.MAX_UPSCALE, 2.0)
        crop = deskview.edges_view(self.desk, 4812, 2120)
        self.assertFalse(deskview.refuses(self.desk, crop, 4812, 2120))

    def test_the_magnet_radius_and_its_mark_are_the_mockup_ones(self):
        """Правка владельца 28.11: радиус 8 мм и метка прилипания — в макете и в порте."""
        html = SHELL.read_text(encoding="utf-8")
        self.assertIn("const SNAP_MM = 8;", html)
        self.assertIn("out.marks.push({ axis, mm:", html)
        self.assertIn("for (const m of S.snapMark) {", html)
        self.assertEqual(deskview.SNAP_MM, 8.0)

    def test_a_crop_short_of_a_panel_is_named(self):
        """Слово о накрытии — поимённо: стадия красит рамку этой панели в красный."""
        crop = deskview.CropView(0.5, -40.0, 0.0)      # кадр уехал левее стола
        self.assertEqual(deskview.uncovered(self.desk, crop, 4812, 2120), ["DP-5"])
        self.assertTrue(deskview.refuses(self.desk, crop, 4812, 2120))


class ThumbRect(unittest.TestCase):
    """Правка владельца 28.11.2026, п. 5: превью кадра 160×90 с окном стола.

    Числа сверяются с `S.thumbRect` макета (`drawThumb`), который самопроверка
    меряет на 4812×2120: `[0, 9.8, 160, 70.5]`.
    """

    def setUp(self):
        self.desk = live_desk()

    def test_the_canvas_size_is_the_mockup_one(self):
        html = SHELL.read_text(encoding="utf-8")
        self.assertIn('<canvas id="thumb" width="160" height="90">', html)
        self.assertEqual((deskview.THUMB_W, deskview.THUMB_H), (160, 90))

    def test_the_window_lands_where_the_mockup_measured_it(self):
        crop = deskview.edges_view(self.desk, 4812, 2120)
        rect = deskview.thumb_rect(self.desk, crop, 4812, 2120)
        self.assertEqual([round(v, 1) for v in (rect.x, rect.y, rect.w, rect.h)],
                         [0.0, 9.8, 160.0, 70.5])

    def test_the_whole_photo_fits_the_canvas(self):
        crop = deskview.fit_cover(self.desk, 2000, 1500)
        rect = deskview.thumb_rect(self.desk, crop, 2000, 1500)
        self.assertGreaterEqual(rect.x, 0.0)
        self.assertGreaterEqual(rect.y, 0.0)
        self.assertLessEqual(rect.x + rect.w, deskview.THUMB_W + 1e-9)
        self.assertLessEqual(rect.y + rect.h, deskview.THUMB_H + 1e-9)

    def test_a_pan_moves_the_window_inside_the_photo(self):
        moved = deskview.thumb_rect(self.desk, deskview.CropView(0.5, 100.0, 0.0), 2000, 1500)
        still = deskview.thumb_rect(self.desk, deskview.CropView(0.5, 0.0, 0.0), 2000, 1500)
        # превью вписывает кадр целиком: по 2000×1500 в 160×90 связывает высоту
        self.assertAlmostEqual(moved.x - still.x, 100.0 * min(160 / 2000.0, 90 / 1500.0),
                               places=6)


class Purity(unittest.TestCase):
    def test_deskview_does_not_know_about_gtk(self):
        """Модуль обязан тестироваться без дисплея: никакого `gi` в импортах."""
        src = Path(deskview.__file__).read_text(encoding="utf-8")
        for token in ("gi.require_version", "from gi.repository", "Gtk."):
            self.assertNotIn(token, src, f"deskview тянет GTK через {token}")


if __name__ == "__main__":
    unittest.main()
