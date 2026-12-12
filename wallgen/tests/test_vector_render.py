"""Рендер и кроп: размер выхода, детерминизм md5, имя *desk.png, чанки provenance."""

import hashlib
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import vector_render
from tests.test_vector_engine import Desk3


class Refusal(unittest.TestCase):
    """Отказ вслух проверяется без самого Inkscape: подменяется только поиск бинаря."""

    def test_missing_inkscape_is_refused_by_name(self):
        with mock.patch.object(vector_render.shutil, "which", return_value=None):
            with self.assertRaises(vector_render.InkscapeMissing) as cm:
                vector_render.find_inkscape()
        self.assertIn("apt install inkscape", str(cm.exception))
        self.assertIn("librsvg", str(cm.exception))


@unittest.skipUnless(Path("/usr/bin/inkscape").exists(), "нет /usr/bin/inkscape")
class Render(unittest.TestCase):
    def setUp(self):
        # Временный каталог, а не `.tmp-render` внутри репозитория: иначе в
        # `git status` висит неотслеживаемый каталог с 90 кадрами.
        self.tmp = Path(tempfile.mkdtemp(prefix="wallgen-vector-"))
        self.svg = self.tmp / "svg"

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def md5(self, path):
        return hashlib.md5(path.read_bytes()).hexdigest()[:12]

    def render(self, slug="f07", seed=1):
        return vector_render.render_desk(slug, Desk3(), self.tmp, seed=seed,
                                         svg_dir=self.svg)

    def test_two_runs_give_one_md5(self):
        first = {p: self.md5(p) for p in self.render()["panels"]}
        self.assertEqual(first, {p: self.md5(p) for p in self.render()["panels"]})

    def test_names_end_with_desk_png(self):
        res = self.render()
        self.assertEqual(len(res["panels"]), 3)
        for p in res["panels"]:
            self.assertTrue(p.name.endswith("desk.png"), p.name)
            self.assertTrue(p.name.startswith("f07-"), p.name)

    def test_sizes_equal_the_panel_rects(self):
        for p, panel in zip(self.render()["panels"], Desk3.panels):
            with Image.open(p) as im:
                self.assertEqual(im.size, (panel.canvas[2], panel.canvas[3]))

    def test_chunks_are_present(self):
        res = self.render(seed=7)
        with Image.open(res["panels"][1]) as im:
            self.assertEqual(im.info.get("wallgen.style"), "f07")
            self.assertEqual(str(im.info.get("wallgen.seed")), "7")

    def test_svg_lands_in_the_source_of_truth_dir(self):
        res = self.render()
        self.assertEqual(res["svg"], self.svg / "f07.svg")
        self.assertTrue(res["svg"].is_file())

    def test_crop_refuses_a_canvas_of_the_wrong_size(self):
        # Холст не 4024x1920 — значит Rect'ы панелей относятся к другой геометрии
        bad = self.tmp / "bad_canvas.png"
        Image.new("RGB", (100, 50), "#FCECD4").save(bad)
        with self.assertRaises(vector_render.RenderRefused) as cm:
            vector_render.crop_panels(bad, Desk3(), self.tmp / "out")
        self.assertIn("кроп по панелям", str(cm.exception))
        self.assertEqual(list((self.tmp / "out").glob("*.png")), [])


if __name__ == "__main__":
    unittest.main()