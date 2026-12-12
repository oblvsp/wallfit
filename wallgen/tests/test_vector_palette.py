"""Реестр 30 сюжетов: слаг, палитра в hex, у каждого есть фон и хотя бы один акцент.

Контрастного гейта здесь нет намеренно (спека §4, решение владельца 12.12 «Давай А»):
на измеренных кадрах >= 3:1 выполняется для 14 из 30 сюжетов, поэтому читательскость
первого планового цвета становится отчётом в приёмке рендера (задача 9), а не тестом
таблицы hex. `luminance`/`contrast` остаются в файле — ими пользуется отчёт задачи 9.
"""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import vector_engine

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
SLUGS = [f"f{i:02d}" for i in range(1, 31)]


def luminance(hx: str) -> float:
    r, g, b = (int(hx[i:i + 2], 16) / 255.0 for i in (1, 3, 5))

    def f(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


class Registry(unittest.TestCase):
    def test_thirty_scenes_and_no_gaps(self):
        self.assertEqual(sorted(vector_engine.SCENES), sorted(SLUGS))
        self.assertEqual(len(vector_engine.SCENES), 30)

    def test_every_color_is_a_hex(self):
        for slug, sc in vector_engine.SCENES.items():
            for hx in sc.palette:
                self.assertRegex(hx, HEX, f"{slug}: {hx}")

    def test_every_scene_has_a_background_and_an_accent(self):
        for slug, sc in vector_engine.SCENES.items():
            self.assertGreaterEqual(len(sc.palette), 2, f"{slug}: палитра из {len(sc.palette)} цветов")
            self.assertEqual(len(set(sc.palette)), len(sc.palette), f"{slug}: дубликат цвета")

    def test_title_and_note_are_filled(self):
        # источник — prompts.txt, раздел `== gigachat minimal ==` (Ruling 8 в ledger):
        # title из заголовка `fNN name`, note из base-промпта левой панели
        for slug, sc in vector_engine.SCENES.items():
            self.assertTrue(sc.title.strip(), f"{slug}: пустой title")
            self.assertTrue(sc.note.strip(), f"{slug}: пустой note")
            self.assertIn(slug, sc.title, f"{slug}: title не содержит слаг")

    def test_measured_palettes_are_untouched(self):
        # 4 сюжета, где hex снят прогоном 12.12 и воспроизведён дословно (спека §4)
        self.assertEqual(vector_engine.SCENES["f12"].palette[:2], ("#FCF4DC", "#ECBC5C"))
        self.assertEqual(vector_engine.SCENES["f22"].palette[:2], ("#FCF4E4", "#E4C49C"))
        self.assertEqual(vector_engine.SCENES["f30"].palette[:2], ("#040C24", "#041C3C"))
        self.assertEqual(vector_engine.SCENES["f07"].palette[:2], ("#FCECD4", "#042C64"))


if __name__ == "__main__":
    unittest.main()