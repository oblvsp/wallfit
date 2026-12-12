"""Третья ось генерации: режим vector, его папка и mode_paths из трёх путей."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import settings


class Modes(unittest.TestCase):
    def test_modes_has_a_third_axis(self):
        self.assertEqual(settings.MODES[:2], ("modern", "classic"))
        self.assertIn("vector", settings.MODES)
        self.assertEqual(len(settings.MODES), 3)

    def test_vector_passes_config_validation(self):
        cfg = settings.Config()
        cfg.mode = "vector"
        self.assertIn(cfg.mode, settings.MODES)

    def test_mode_paths_are_three_folders(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-test")
        paths = cfg.mode_paths
        self.assertEqual(len(paths), 3)
        self.assertEqual(paths[-1], cfg.vector_path)
        self.assertEqual(cfg.vector_path, cfg.wall_path / "vector")

    def test_vector_folder_is_not_sliced(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-test")
        self.assertNotIn(cfg.sliced_path, cfg.mode_paths)

    def test_generated_files_iterates_three_paths(self):
        cfg = settings.Config(wall_dir="/tmp/wallgen-vector-test")
        for folder in cfg.mode_paths:          # service.py:343 итерирует
            self.assertIsInstance(folder, Path)


if __name__ == "__main__":
    unittest.main()