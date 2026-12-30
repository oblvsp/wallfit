"""Seed обязан заметно менять кадр: средним abs diff по стилям Modern.

Порог FLOOR = 3.0 (шкала 0..255) выбран до правки генератора: базовый замер
12.12 (`~/.cache/wallgen-evidence/seed-mad.py`) дал gridhorizon и lattice 0.000,
dune 0.92, rain 1.08 — то есть часть стилей seed вообще не трогала. Тест фиксирует
требование «разные seed дают различимые кадры» во всех 20 стилях Modern (12.12: +6).
"""
import unittest

from wallgen_app import engine

L = engine.Layout(width=320, height=180, monitors=())
FLOOR = 3.0


def _frame(slug: str, seed: int) -> bytes:
    st = engine.STYLES[slug]
    if st.pipeline is not None:
        return st.pipeline(seed, L, 1.0).tobytes()
    return st.field(320, 180, seed, L, 1.0)


def _mad(a: bytes, b: bytes) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


class ModernSeedInfluence(unittest.TestCase):
    def test_every_modern_style_changes_visibly_between_seeds(self):
        weak = []
        for slug in engine.STYLES:
            m12 = _mad(_frame(slug, 1), _frame(slug, 2))
            m13 = _mad(_frame(slug, 1), _frame(slug, 3))
            if m12 < FLOOR or m13 < FLOOR:
                weak.append(f"{slug}({m12:.2f}/{m13:.2f})")
        self.assertEqual(weak, [], f"seed почти не меняет кадр: {weak}")


if __name__ == "__main__":
    unittest.main()
