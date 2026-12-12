"""Шесть новых стилей Modern обязаны проходить COMFORT_LIMITS без приглушения.

Базовая линия 12.12 (`~/.cache/wallgen-evidence/style-comfort-baseline.py`): из
существующих 14 стилей на 640×360 seed 7 `within()` не проходит troе — aurora
(icon_sd 19.2 > 19), deepfield (mean 40.7 > 40), mesh (mean 44.0 > 40); в
продакшене их спасает цикл приглушения `render()` (k = 0.78/0.58/0.42). Новые
стили проектируются «sharp & clean» с первой итерации, поэтому гейт строже:
метрика на k = 1.0 без запаса на приглушение. Существующие стили не трогаются.
"""
import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import engine, settings

NEW = ("topo", "prism", "arcs", "monolith", "waves", "zen")

MON = (engine.Monitor("screen", 0, 0, 640, 360),)
L = engine.Layout(width=640, height=360, monitors=MON)


def _frame(slug: str, seed: int = 7) -> Image.Image:
    st = engine.STYLES[slug]
    if st.pipeline is not None:
        return st.pipeline(seed, L, 1.0)
    return Image.frombytes("RGB", (640, 360), st.field(640, 360, seed, L, 1.0))


class NewStyles(unittest.TestCase):
    def test_new_styles_are_in_the_registry(self):
        for slug in NEW:
            self.assertIn(slug, engine.STYLES, f"{slug} нет в реестре STYLES")
            self.assertIn(slug, settings.ALL_STYLES, f"{slug} нет в settings.ALL_STYLES")

    def test_every_new_style_is_comfortable_without_dimming(self):
        bad = []
        for slug in NEW:
            for seed in (3, 7):
                m = engine.measure(_frame(slug, seed), L)
                if not m.within():
                    bad.append(f"{slug}(seed {seed}): {m.as_dict()}")
        self.assertEqual(bad, [], f"стиль не проходит COMFORT_LIMITS без приглушения: {bad}")


if __name__ == "__main__":
    unittest.main()