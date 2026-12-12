"""Seed обязан заметно менять кадр: Modern — средним abs diff, вектор — SVG и рендером.

Порог FLOOR = 3.0 (шкала 0..255) выбран до правки генератора: базовый замер
12.12 (`~/.cache/wallgen-evidence/seed-mad.py`) дал gridhorizon и lattice 0.000,
dune 0.92, rain 1.08 — то есть часть стилей seed вообще не трогала. Тест фиксирует
требование «разные seed дают различимые кадры» во всех 20 стилях Modern (12.12: +6).
"""
import hashlib
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from wallgen_app import engine, vector_render, vector_engine

from tests.test_vector_engine import Desk3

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


class VectorSeedInfluence(unittest.TestCase):
    def test_seed_zero_is_the_registry_svg(self):
        desk = Desk3()
        for slug in vector_engine.SCENES:
            self.assertEqual(vector_engine.build_svg(slug, desk),
                             vector_engine.build_svg(slug, desk, seed=0),
                             f"{slug}: seed 0 обязан совпадать с реестром байт-в-байт")

    def test_seed_changes_svg_without_breaking_the_registry(self):
        desk = Desk3()
        for slug in vector_engine.SCENES:
            base = vector_engine.build_svg(slug, desk)
            var = vector_engine.build_svg(slug, desk, seed=7)
            self.assertNotEqual(base, var, f"{slug}: seed 7 дал тот же SVG")
            self.assertEqual(vector_engine.primitive_count(base),
                             vector_engine.primitive_count(var),
                             f"{slug}: seed изменил число примитивов")
            self.assertEqual(set(re.findall(r"#[0-9A-F]{6}", base)),
                             set(re.findall(r"#[0-9A-F]{6}", var)),
                             f"{slug}: seed вывел кадр за пределы палитры сюжета")


class VectorSeedRender(unittest.TestCase):
    def test_two_seeds_render_different_panels(self):
        if not shutil.which("inkscape"):
            self.skipTest("inkscape нет: интеграционный рендер не запускается")
        desk = Desk3()
        digests = []
        with tempfile.TemporaryDirectory() as tmp:
            for seed in (1, 2):
                res = vector_render.render_desk("f07", desk, Path(tmp), seed=seed, style="f07")
                # md5 файла ловит и метаданные PNG (wallgen.seed), поэтому сверяем пиксели
                with Image.open(res["panels"][0]) as im:
                    digests.append(hashlib.md5(im.convert("RGB").tobytes()).hexdigest())
        self.assertNotEqual(digests[0], digests[1], "два seed дали одинаковые пиксели")


if __name__ == "__main__":
    unittest.main()