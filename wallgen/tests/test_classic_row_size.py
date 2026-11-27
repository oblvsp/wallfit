"""Непреложное условие `compose()`: техника отдаёт ровно `low_w*3` байт в строке.

`_rows_to_image(rows, *p.low)` требует точного числа байт, иначе Pillow падает
`ValueError: not enough image data` — на столе 2026-11-27 это поймал `04-fire`
(правая панель 1080 px, портрет, низкий буфер 135 px — нечётная ширина, и
`bytes(col) * (w // sw)` недодала 3 байта в каждой строке).
"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import classic  # noqa: E402

PANELS = (
    # (x, y, w, h, step) -> низкий буфер 67x120 и 45x56: ширины нечётные
    (0, 26, 134, 240, 2),
    (134, 0, 270, 336, 6),
)
GEO = classic.Geometry(404, 336, tuple(classic.Panel(*p) for p in PANELS))


class RowSize(unittest.TestCase):
    def test_every_preset_returns_exact_rows(self):
        for slug, _title, tech, pal in classic.PRESETS:
            for i, panel in enumerate(PANELS):
                low_w, low_h = panel[2] // panel[4], panel[3] // panel[4]
                with self.subTest(preset=slug, panel=i, low=(low_w, low_h)):
                    rows = classic.TECH[tech](low_w, low_h, 42, i, pal, GEO)
                    self.assertEqual(len(rows), low_h)
                    short = [n for n, r in enumerate(rows) if len(r) != low_w * 3]
                    self.assertEqual(short, [], "строк неполной ширины: %r" % short[:3])

    def test_rows_to_image_accepts_them(self):
        for slug, _title, tech, pal in classic.PRESETS:
            for i in range(len(PANELS)):
                with self.subTest(preset=slug, panel=i):
                    rows = classic.TECH[tech](*GEO.low(i), 7, i, pal, GEO)
                    im = classic._rows_to_image(rows, *GEO.low(i))
                    self.assertEqual(im.size, GEO.low(i))


if __name__ == "__main__":
    unittest.main()
