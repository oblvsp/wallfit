"""Круг 8: три находки рецензента от 29.11 (круг 7) против макета и движка.

Проверяется без дисплея: числа те же, что печатает живое окно на фикстуре
`fixtures/probe-three.json` (стол 1203×530 мм, полотно 4024×1920, самый плотный
монитор DP-5 = 3.7925926 px/мм). Поводы:

* §4 — «источник» показывал 2305×1016 и 641×282 там, где у файла 2304 и 640 px:
  поле масштаба печатается шестью знаками (`to_fields`), окно читает масштаб
  обратно из текста, и `Math.ceil` из макета (591) превращает потерю 4-го знака
  в лишний пиксель;
* §3.1 — запятая как десятичный разделитель и мусор в поле молча откатывали кадр
  к правилу «по краям стола», а строка состояния печатала другой масштаб;
* §3.2 — ячейка «вердикт» строится только из первой двери (`uncovered`), хотя
  `refuses()` и `rc_of` их две; при отказе по апскейлу таблица оставалась зелёной.
"""

import json
import math
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import deskview, wallfit

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"

# Кадр ровно по ширине стола при 2304 px: масштаб 0.522135416…, в поле «0.522135».
WIDE_W, WIDE_H = 2304, 1024
# Маленький кадр: те же 1203 мм на 640 px, апскейл 7.129× — отказ по второй двери.
SMALL_W, SMALL_H = 640, 480


class Stamp(unittest.TestCase):
    """§4: целое число пикселей стола не имеет права расти от округления поля."""

    def setUp(self):
        self.desk = wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))

    def seeded(self, img_w: int, img_h: int):
        """Кадр так, как его получает окно: посев в поля и чтение текста обратно."""
        crop = deskview.edges_view(self.desk, img_w, img_h)
        return deskview.crop_from_fields(self.desk, img_w, img_h, **crop.to_fields())

    def test_a_wide_frame_reports_the_width_the_file_has(self):
        got = deskview.summary(self.desk, self.seeded(WIDE_W, WIDE_H), WIDE_W, WIDE_H)
        self.assertEqual(got.stamp, (2304, 1016), f"поле печатает «{got.mm_per_px:.6f}», "
                         f"стол занимает {self.desk.width_mm / got.mm_per_px} px источника")

    def test_a_small_frame_reports_640_rather_than_641(self):
        got = deskview.summary(self.desk, self.seeded(SMALL_W, SMALL_H), SMALL_W, SMALL_H)
        self.assertEqual(got.stamp[0], 640)

    def test_the_round_trip_source_is_the_six_digit_field(self):
        """Сам механизм: точный масштаб даёт 2304.0, напечатанный — 2304.0018."""
        exact = deskview.edges_view(self.desk, WIDE_W, WIDE_H).mm_per_px
        printed = float(f"{exact:.6f}")
        self.assertAlmostEqual(self.desk.width_mm / exact, 2304.0, places=9)
        self.assertGreater(self.desk.width_mm / printed, 2304.0 + 1e-3)

    def test_the_tolerance_never_eats_a_real_pixel(self):
        """Допуск снимает только потерю печати: 2304.4 px стола остаются 2305."""
        mpp = self.desk.width_mm / (WIDE_W + 0.4)
        got = deskview.summary(self.desk, deskview.CropView(mpp, 0.0, 0.0), WIDE_W, WIDE_H)
        self.assertEqual(got.stamp[0], 2305)
        self.assertTrue(math.isclose(self.desk.width_mm / mpp, WIDE_W + 0.4, rel_tol=1e-12))


class NumberFields(unittest.TestCase):
    """§3.1: разделитель и неразобранное поле."""

    def setUp(self):
        self.desk = wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))

    def test_comma_is_a_decimal_separator_in_a_single_number_field(self):
        self.assertEqual(deskview.parse_num("0,5"), 0.5)
        self.assertEqual(deskview.parse_num(" 9,5 "), 9.5)
        self.assertEqual(deskview.parse_num("9.5"), 9.5)

    def test_a_pair_field_still_splits_on_the_comma(self):
        """«u,v» остаётся «u,v»: запятая там — разделитель аргументов, не десятичная.

        Кадр 2406×1060 px на фотографии 2304×1024: якорь `1,0.5` прижимает правый
        и нижний края, то есть пара прочитана парой, а не разобранное число.
        """
        crop = deskview.crop_from_fields(self.desk, WIDE_W, WIDE_H,
                                         mm_per_px="0.5", focus="1,0.5")
        self.assertEqual((round(crop.x_px, 6), round(crop.y_px, 6)), (-102.0, -18.0))

    def test_the_same_frame_from_a_comma_and_from_a_dot(self):
        a = deskview.crop_from_fields(self.desk, WIDE_W, WIDE_H, mm_per_px="0,5")
        b = deskview.crop_from_fields(self.desk, WIDE_W, WIDE_H, mm_per_px="0.5")
        self.assertEqual((a.mm_per_px, a.x_px, a.y_px), (b.mm_per_px, b.x_px, b.y_px))
        self.assertEqual(a.mm_per_px, 0.5)

    def test_garbage_is_named_instead_of_falling_back(self):
        """Имена — ключи `slice_fields`: окно по ним и красит поле."""
        self.assertEqual(deskview.bad_frame_fields(mm_per_px="abc"), ("mm_per_px",))
        self.assertEqual(deskview.bad_frame_fields(mm_per_px=""), ())
        self.assertEqual(deskview.bad_frame_fields(mm_per_px="0.5", focus="0.5"),
                         ("focus",))
        self.assertEqual(deskview.bad_frame_fields(mm_per_px="0.5", shift="1"),
                         ("shift",))
        self.assertEqual(deskview.bad_frame_fields(mm_per_px="0", focus="2,0"),
                         ("mm_per_px", "focus"))

    def test_a_single_number_field_is_checked_too(self):
        self.assertEqual(deskview.bad_frame_fields(mm_per_px="0.5", allow_upscale="полтора"),
                         ("allow_upscale",))
        self.assertEqual(deskview.bad_frame_fields(mm_per_px="0.5", allow_upscale=""), ())
        self.assertEqual(deskview.bad_frame_fields(mm_per_px="0,5", allow_upscale="9,5"), ())


class VerdictRow(unittest.TestCase):
    """§3.2: у отказа две двери, и таблица обязана знать обе."""

    def setUp(self):
        self.desk = wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))

    def rows(self, img_w: int, img_h: int, name: str):
        crop = deskview.edges_view(self.desk, img_w, img_h)
        sum_ = deskview.summary(self.desk, crop, img_w, img_h)
        return sum_, dict((k, (v, cls)) for k, v, cls
                          in deskview.read_rows(sum_, img_w, img_h, name))

    def test_upscale_only_refusal_is_red_in_the_table(self):
        sum_, row = self.rows(SMALL_W, SMALL_H, "small.png")
        self.assertEqual(deskview.rc_of(sum_), 8)
        self.assertEqual(row["вне кадра"][1], "good")
        self.assertEqual(row["вердикт"][1], "bad", row["вердикт"][0])
        self.assertIn("апскейл", row["вердикт"][0])
        self.assertIn("7.13× > 2.00×", row["вердикт"][0])

    def test_a_covered_frame_still_reads_the_good_verdict(self):
        sum_, row = self.rows(WIDE_W, WIDE_H, "cover.png")
        self.assertEqual(deskview.rc_of(sum_), 0)
        self.assertEqual(row["вердикт"], (deskview.GOOD_VERDICT, "good"))

    def test_the_first_door_keeps_naming_the_panels(self):
        crop = deskview.CropView(0.5, 0.0, 0.0)      # кадр 2406 px шире стола по высоте
        sum_ = deskview.summary(self.desk, crop, 1006, 480)
        row = dict((k, (v, cls)) for k, v, cls in deskview.read_rows(sum_, 1006, 480, "g.png"))
        self.assertTrue(any(not p.covered for p in sum_.plan))
        self.assertEqual(row["вердикт"][1], "bad")
        self.assertIn("DP-", row["вердикт"][0])

    def test_the_reason_is_one_string_for_the_row_and_the_status(self):
        """Слова о причине живут один раз: строка состояния и таблица не разъедутся."""
        sum_ = deskview.summary(self.desk, deskview.edges_view(self.desk, SMALL_W, SMALL_H),
                                SMALL_W, SMALL_H)
        why = deskview.refusal_reason(sum_)
        row = dict((k, v) for k, v, _cls in deskview.read_rows(sum_, SMALL_W, SMALL_H, "s.png"))
        self.assertIn(why, deskview.status_text(sum_))
        self.assertIn(why.split(" (")[0], row["вердикт"])


if __name__ == "__main__":
    unittest.main()
