"""Метка vector: styles_for, library с mode='vector', уборка видит векторную папку,
generate() в векторном режиме пишет три кадра и отказывается применять их."""

import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from PIL import Image, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import engine, gui, service, settings, vector_render
from tests.test_vector_engine import Desk3


class Origin(unittest.TestCase):
    def test_origin_label_exists(self):
        self.assertEqual(gui.ORIGINS["vector"], "вектор")

    def test_styles_for_vector_lists_thirty_scenes(self):
        styles = service.styles_for("vector")
        self.assertEqual(len(styles), 30)
        self.assertIn("f01", styles)

    def test_library_finds_vector_items(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-lib")
        folder = cfg.vector_path
        folder.mkdir(parents=True, exist_ok=True)
        meta = PngImagePlugin.PngInfo()
        meta.add_text("wallgen.style", "f07")
        meta.add_text("wallgen.seed", "3")
        Image.new("RGB", (64, 32), "#FCECD4").save(folder / "f07-DP-2_desk.png", pnginfo=meta)
        items = [i for i in service.library(cfg) if i.mode == "vector"]
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0].style, "f07")

    def test_file_without_chunk_is_not_ours(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-lib2")
        cfg.vector_path.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (8, 8), "#FFFFFF").save(cfg.vector_path / "chuzhoy_desk.png")
        self.assertEqual(service._generated_files(cfg), [])

    def test_generated_path_follows_the_mode(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-lib3")
        self.assertEqual(cfg.mode, "modern")
        self.assertEqual(cfg.generated_path, cfg.modern_path)
        cfg.mode = "classic"
        self.assertEqual(cfg.generated_path, cfg.classic_path)
        cfg.mode = "vector"
        self.assertEqual(cfg.generated_path, cfg.vector_path)

    def test_gui_modes_offers_the_vector_axis(self):
        slugs = [slug for slug, _ in gui.MODES]
        self.assertEqual(slugs, ["modern", "classic", "vector"])
        for _, label in gui.MODES:
            self.assertTrue(label.strip(), f"пустая подпись режима {slugs}")


# Геометрия стенда без бинаря: `render_desk` нужен `wallfit.Desk`, а `generate`
# получает `Layout`, у которого стол лежит в поле `desk` (engine.py:194).
LAYOUT3 = engine.Layout(width=4024, height=1920, monitors=(), desk=Desk3())


class Generate(unittest.TestCase):
    def test_generate_in_vector_mode_refuses_to_apply(self):
        # отказ обязан быть ДО первого экспорта: `generate_many` зовёт `generate`
        # в цикле, и отказ на последнем кадре означал бы 29 отрендеренных впустую
        cfg = settings.Config(wall_dir=tempfile.mkdtemp(prefix="wallgen-vector-gen-"))
        cfg.mode = "vector"
        with self.assertRaises(ValueError) as cm:
            service.generate(cfg, "f07", seed=7, apply_after=True, layout=LAYOUT3)
        self.assertIn("picture-uri", str(cm.exception))
        self.assertEqual(list(cfg.vector_path.glob("*.png")), [])

    def test_generate_many_refuses_apply_before_any_render(self):
        tmp = Path(tempfile.mkdtemp(prefix="wallgen-vector-many-"))
        cfg = settings.Config(wall_dir=str(tmp))
        cfg.mode = "vector"
        # Без проверки текста этот тест зелёный и до правки: `generate` бросает
        # `ValueError("неизвестный стиль: f07")`, а `assertRaises(ValueError)` его принимает.
        with self.assertRaises(ValueError) as cm:
            service.generate_many(cfg, ["f01", "f07"], count=2, apply_after=True,
                                  layout=LAYOUT3)
        self.assertIn("picture-uri", str(cm.exception))
        self.assertEqual(list(cfg.vector_path.glob("*.png")), [])
        self.assertEqual(list(cfg.modern_path.glob("*.png")), [])

    @unittest.skipUnless(shutil.which("inkscape"), "нет inkscape")
    def test_generate_in_vector_mode_writes_three_frames(self):
        tmp = Path(tempfile.mkdtemp(prefix="wallgen-vector-render-"))
        cfg = settings.Config(wall_dir=str(tmp))
        cfg.mode = "vector"
        # SVG уходит в каталог данных приложения; в тесте он подменён, иначе прогон
        # тронет настоящий `~/.local/share/wallgen-app/vector/`
        with mock.patch.object(vector_render, "SVG_DIR", tmp / "svg"):
            res = service.generate(cfg, "f07", seed=7, layout=LAYOUT3)
        self.assertEqual(sorted(Path(p).name for p in res["panels"]),
                         ["f07-00000007-DP-2_desk.png", "f07-00000007-DP-5_desk.png",
                          "f07-00000007-HDMI-0_desk.png"])
        self.assertTrue((tmp / "svg" / "f07-00000007.svg").is_file())
        style, seed = service._png_meta(Path(res["panels"][0]))
        self.assertEqual((style, seed), ("f07", "7"))
        self.assertEqual(res["seed"], 7)
        self.assertEqual(res["style"], "f07")
        self.assertGreater(res["size"], 0)
        self.assertGreaterEqual(res["elapsed"], 0.0)
        self.assertIn("mean", res["metrics"])
        self.assertIn("p95", res["metrics"])


if __name__ == "__main__":
    unittest.main()
