"""Реестр 30 сюжетов: слаг, палитра в hex, у каждого есть фон и хотя бы один акцент.

Контрастного гейта здесь нет намеренно (спека §4, решение владельца 12.12 «Давай А»):
на измеренных кадрах >= 3:1 выполняется для 14 из 30 сюжетов, поэтому читательскость
первого планового цвета становится отчётом в приёмке рендера (задача 9), а не тестом
таблицы hex. Скрипт приёмки задачи 9 считает яркости сам, своей функцией.
"""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import vector_engine

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
SLUGS = [f"f{i:02d}" for i in range(1, 31)]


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

    def test_every_palette_color_is_a_theme_token(self):
        # Задача 10 (12.12): палитры сняты с кадров отменены — теперь каждый цвет
        # палитры сюжета обязан быть токеном варианта v1 темы LMintAI. Набор берётся
        # из API приложения (palettes.get), а не хардкодится и не читается из JSON.
        from wallgen_app import palettes

        # 10 различных значений варианта v1; hex в palette.json заглавный, в файлах
        # темы строчный, поэтому сравниваем через приведение регистра
        theme_tokens = frozenset(v.upper() for v in palettes.get("v1").tokens.values())
        for slug, sc in vector_engine.SCENES.items():
            for hx in sc.palette:
                self.assertIn(hx.upper(), theme_tokens, f"{slug}: {hx} не токен темы v1")

    def test_every_palette_starts_with_a_dark_theme_background(self):
        # Фон кортежа палитры — тёмный токен темы (bg или surface/panel); на тёмном
        # фоне тёмный предмет дал бы сплошную панель без контуров (дефект задачи 10).
        from wallgen_app import palettes

        dark_bg = frozenset(
            {palettes.get("v1").tokens["bg"].upper(),
             palettes.get("v1").tokens["surface"].upper()})
        for slug, sc in vector_engine.SCENES.items():
            self.assertIn(sc.palette[0].upper(), dark_bg, f"{slug}: фон {sc.palette[0]}")


if __name__ == "__main__":
    unittest.main()
