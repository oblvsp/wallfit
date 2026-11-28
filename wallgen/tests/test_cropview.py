"""Математика кадра: как рамка стола лежит на фотографии и что из этого видит CLI.

Числа взяты из `tools/wallfit-desk.html`, где этот кадр жил до переноса в GTK:
`coverMpp`/`containMpp` (строки 352-353), тяга и зум вокруг курсора (1287-1312),
магнит в 8 мм (378) и печать рецепта `--mm-per-px … --focus 0,0 --shift x,y`
(926-947). Проверяется без дисплея и без GTK: на вход миллиметры и пиксели.
"""

import json
import math
import unittest
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import deskview, wallfit

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"

# кадр ровно в полотно стола: 4024×1920 px
IMG_W, IMG_H = 4024, 1920


class Crop(unittest.TestCase):
    def setUp(self):
        self.desk = wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))

    # ------------------------------------------------------------- пресеты

    def test_cover_centering(self):
        v = deskview.fit_cover(self.desk, IMG_W, IMG_H)
        self.assertAlmostEqual(v.mm_per_px, max(1203.0 / IMG_W, 530.0 / IMG_H), places=12)
        self.assertAlmostEqual(v.x_px, 0.0, places=9)
        self.assertAlmostEqual(v.y_px, (IMG_H - 530.0 / v.mm_per_px) / 2, places=9)

    def test_contain_puts_the_window_wider_than_the_photo(self):
        """contain меньше cover: окно стола в пикселях кадра больше самого кадра."""
        v = deskview.fit_contain(self.desk, IMG_W, IMG_H)
        self.assertLess(v.mm_per_px, deskview.fit_cover(self.desk, IMG_W, IMG_H).mm_per_px)
        self.assertLess(v.x_px, 0.0)
        self.assertAlmostEqual(v.mm_per_px, min(1203.0 / IMG_W, 530.0 / IMG_H), places=12)

    def test_one_to_one_uses_the_worst_panel(self):
        """1 мм на экране = столько пикселей, сколько даёт самый плотный монитор."""
        v = deskview.one_to_one(self.desk)
        self.assertAlmostEqual(v.mm_per_px, 1.0 / 3.7925925925925927, places=12)
        self.assertAlmostEqual(v.mm_per_px, 270.0 / 1024.0, places=12)

    # ------------------------------------------------------------- тяга

    def test_pan_moves_the_frame_opposite_to_the_pointer(self):
        """Палец на 10 мм вправо — кадр уезжает влево на 10 мм / масштаб."""
        v = deskview.fit_cover(self.desk, IMG_W, IMG_H)
        moved = v.pan(10.0, 0.0)
        self.assertAlmostEqual(moved.x_px, v.x_px - 10.0 / v.mm_per_px, places=9)
        self.assertAlmostEqual(moved.y_px, v.y_px, places=12)
        self.assertEqual(moved.mm_per_px, v.mm_per_px)

    # ------------------------------------------------------------- зум

    def test_zoom_keeps_the_point_under_the_cursor(self):
        """Точка кадра под курсором после зума остаётся под курсором — как в HTML."""
        v = deskview.fit_cover(self.desk, IMG_W, IMG_H)
        rel_mm = 315.0 - self.desk.left_mm  # левый край DP-2
        before = v.x_px + rel_mm / v.mm_per_px
        z = v.zoom_at(1.5, rel_mm, 0.0)
        after = z.x_px + rel_mm / z.mm_per_px
        self.assertAlmostEqual(before, after, places=9)
        self.assertAlmostEqual(z.mm_per_px, v.mm_per_px * 1.5, places=12)

    def test_zoom_refuses_a_non_positive_scale(self):
        v = deskview.fit_cover(self.desk, IMG_W, IMG_H)
        self.assertEqual(v.zoom_at(0.0, 0.0, 0.0), v)

    def test_a_wheel_notch_is_the_mockups_exponential(self):
        """`Math.exp(-deltaY * 0.0012)` при типовой высоте шага 100 px; вверх — приближение."""
        self.assertAlmostEqual(deskview.wheel_step(-1.0), math.exp(-0.12), places=12)
        self.assertAlmostEqual(deskview.wheel_step(1.0) * deskview.wheel_step(-1.0), 1.0,
                               places=12)
        self.assertEqual(deskview.wheel_step(0.0), 1.0)

    # ------------------------------------------------------------- окна

    def test_src_rect_is_the_panel_window_in_photo_pixels(self):
        v = deskview.fit_cover(self.desk, IMG_W, IMG_H)
        panel = next(p for p in self.desk.panels if p.name == "DP-2")
        rect = v.src_rect(self.desk, panel)
        inv = 1.0 / v.mm_per_px
        self.assertAlmostEqual(rect.x, v.x_px + (315.0 - 20.0) * inv, places=9)
        self.assertAlmostEqual(rect.y, v.y_px + (72.0 - 0.0) * inv, places=9)
        self.assertAlmostEqual(rect.w, 598.0 * inv, places=9)
        self.assertAlmostEqual(rect.h, 336.0 * inv, places=9)

    def test_photo_rect_is_the_frame_measured_back_in_millimetres(self):
        """cover: по связывающей оси кадр совпадает со столом впритык, по другой — перекрывает."""
        v = deskview.fit_cover(self.desk, IMG_W, IMG_H)
        r = v.photo_rect(self.desk, IMG_W, IMG_H)
        self.assertAlmostEqual(r.w, 1203.0, places=6)
        self.assertGreaterEqual(r.h, 530.0)
        self.assertAlmostEqual(r.x, self.desk.left_mm - v.x_px * v.mm_per_px, places=9)

    # ------------------------------------------------------------- магнит

    def magnet(self, off_mm: float):
        """Кадр, у которого правый край на `off_mm` правее правого края DP-2.

        По `y` кадр ставится в 500 px: ближайший край панели по вертикали от него
        на 55 px (16,5 мм), так что метка по `y` не появляется ни при каком допуске
        и тесты проверяют только горизонталь.
        """
        inv = 1.0 / deskview.fit_cover(self.desk, IMG_W, IMG_H).mm_per_px
        target = IMG_W - (315.0 + 598.0 - self.desk.left_mm) * inv
        return target, deskview.CropView(1.0 / inv, target + off_mm * inv, 500.0)

    def test_the_magnet_radius_is_eight_millimetres(self):
        """Правка владельца 28.11: 3 мм на окне = 1,56 экр. px — кадр не прилипал."""
        self.assertEqual(deskview.SNAP_MM, 8.0)

    def test_snap_gives_the_view_and_the_edges_it_stood_on(self):
        """`snap()` возвращает и кадр, и метки, как `{xPx, yPx, marks}` оболочки."""
        target, v = self.magnet(2.0)
        snap = v.snap(self.desk, IMG_W, IMG_H)
        self.assertAlmostEqual(snap.view.x_px, target, places=6)
        self.assertEqual([(m.axis, m.mm) for m in snap.marks], [("x", 913.0)])

    def test_five_millimetres_snap_now_though_the_old_radius_missed_them(self):
        target, v = self.magnet(5.0)
        self.assertAlmostEqual(v.snap(self.desk, IMG_W, IMG_H).view.x_px, target, places=6)

    def test_nothing_sticks_outside_the_radius_and_no_mark_is_left(self):
        target, v = self.magnet(9.0)
        snap = v.snap(self.desk, IMG_W, IMG_H)
        self.assertAlmostEqual(snap.view.x_px, v.x_px, places=9)
        self.assertEqual(snap.marks, ())

    # ------------------------------------------------------------- рецепт

    def test_to_fields_prints_the_recipe_of_the_shell(self):
        """`--mm-per-px` шесть знаков, `--focus 0,0`, `--shift` три знака на ось."""
        v = deskview.CropView(0.2989562624254473, -167.01886792452797, 73.58270989193682)
        f = v.to_fields()
        self.assertEqual(f["mm_per_px"], "0.298956")
        self.assertEqual(f["focus"], "0,0")
        self.assertEqual(f["shift"], "-49.931,21.998")

    def test_negative_zero_is_printed_as_zero(self):
        """Иначе в рецепте появляется «-0,0» — то, чего напечатанный CLI не принимает всерьёз."""
        v = deskview.CropView(0.263671875, -0.0000001, 0.0)
        self.assertEqual(v.to_fields()["shift"], "0.000,0.000")

    def test_fields_are_the_only_three_numbers_the_crop_changes(self):
        keys = set(deskview.fit_cover(
            wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8"))),
            IMG_W, IMG_H).to_fields())
        self.assertEqual(keys, {"mm_per_px", "focus", "shift"})

    # ------------------------------------------------- кадр из полей секции

    def test_empty_fields_seed_the_cover_preset(self):
        """Пустые поля — то же окно, что рисует оболочка при открытии кадра."""
        v = deskview.crop_from_fields(self.desk, IMG_W, IMG_H)
        cover = deskview.fit_cover(self.desk, IMG_W, IMG_H)
        self.assertAlmostEqual(v.mm_per_px, cover.mm_per_px, places=12)
        self.assertAlmostEqual(v.x_px, cover.x_px, places=9)
        self.assertAlmostEqual(v.y_px, cover.y_px, places=9)

    def test_an_explicit_scale_recenters_at_that_scale(self):
        """0.25 мм/px: окно стола в кадре 4812×2120 px против кадра 4024×1920."""
        v = deskview.crop_from_fields(self.desk, IMG_W, IMG_H, mm_per_px="0.25")
        self.assertAlmostEqual(v.mm_per_px, 0.25, places=12)
        self.assertAlmostEqual(v.x_px, (IMG_W - 4812) / 2, places=9)
        self.assertAlmostEqual(v.y_px, (IMG_H - 2120) / 2, places=9)

    def test_shift_adds_millimetres_of_desk_to_the_anchor(self):
        """`--shift` — миллиметры стола ПОСЛЕ якоря (`fit.rs:241`), а не абсолютная позиция.
        Пустой фокус — центр, поэтому −60 мм к cover-окну = −394 − 240 px."""
        v = deskview.crop_from_fields(self.desk, IMG_W, IMG_H,
                                      mm_per_px="0.25", shift="-60,0")
        self.assertAlmostEqual(v.x_px, (IMG_W - 4812) / 2 - 60 / 0.25, places=9)
        self.assertAlmostEqual(v.y_px, (IMG_H - 2120) / 2, places=9)

    def test_focus_is_a_fraction_of_the_room_around_the_window(self):
        """Якорь — доля разницы осей (`u·(img_w − w_px)`): 0,5 — это центр, 0,4 — чуть выше."""
        v = deskview.crop_from_fields(self.desk, IMG_W, IMG_H,
                                      mm_per_px="0.25", focus="0.5,0.4")
        self.assertAlmostEqual(v.x_px, IMG_W * 0.5 - 4812 / 2, places=9)
        self.assertAlmostEqual(v.y_px, (IMG_H - 2120) * 0.4, places=9)

    def test_focus_and_shift_stack_the_way_the_engine_stacks_them(self):
        v = deskview.crop_from_fields(self.desk, IMG_W, IMG_H,
                                      mm_per_px="0.25", focus="0.5,0.4", shift="0,-53")
        self.assertAlmostEqual(v.y_px, (IMG_H - 2120) * 0.4 - 53 / 0.25, places=9)

    def test_the_printed_recipe_round_trips_to_the_same_window(self):
        """`to_fields` печатает `--focus 0,0`, значит пустой фокус и «0,0» — разные якоря,
        и именно с этим рецепт из секции обязан воспроизводить окно, которое рисует стадия."""
        for v in (deskview.fit_cover(self.desk, IMG_W, IMG_H),
                  deskview.fit_contain(self.desk, IMG_W, IMG_H),
                  deskview.fit_cover(self.desk, IMG_W, IMG_H).zoom_at(1.7, 300.0, 40.0)):
            f = v.to_fields()
            back = deskview.crop_from_fields(self.desk, IMG_W, IMG_H, **f)
            # Три знака мм на ось — это доли пикселя, так что окно сходится не точно,
            # а в пределах печатной точности рецепта.
            self.assertAlmostEqual(back.x_px, v.x_px, places=1)
            self.assertAlmostEqual(back.y_px, v.y_px, places=1)

    def test_a_focus_outside_the_unit_interval_is_junk(self):
        """CLI на `--focus 1.5,0` отдаёт rc 3 — поле в секции не должно значить больше."""
        v = deskview.crop_from_fields(self.desk, IMG_W, IMG_H,
                                      mm_per_px="0.25", focus="1.5,0")
        self.assertAlmostEqual(v.x_px, (IMG_W - 4812) / 2, places=9)

    def test_junk_in_a_field_falls_back_to_cover_instead_of_crashing(self):
        """Поле печатает человек: разбор не должен превращаться в трейсбек."""
        v = deskview.crop_from_fields(self.desk, IMG_W, IMG_H,
                                      mm_per_px="abc", shift="не-число")
        self.assertAlmostEqual(v.mm_per_px,
                               deskview.fit_cover(self.desk, IMG_W, IMG_H).mm_per_px,
                               places=12)


if __name__ == "__main__":
    unittest.main()
