"""Измеренные верха панелей живут в конфиге WallGen и переживают запись."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import settings
from wallgen_app.settings import Config

TOPS = {"HDMI-0": 0.0, "DP-2": 4.98, "DP-5": 88.639}


class ConfigSandbox(unittest.TestCase):
    """Каждый тест видит только свой config.json: живой конфиг не трогаем."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wallgen-test-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for name, value in (
            ("CONFIG_DIR", root / "config"),
            ("CONFIG_PATH", root / "config" / "config.json"),
        ):
            self.addCleanup(setattr, settings, name, getattr(settings, name))
            setattr(settings, name, value)
        settings.CONFIG_DIR.mkdir(parents=True, exist_ok=True)

    def read(self, data):
        settings.CONFIG_PATH.write_text(json.dumps(data), encoding="utf-8")
        return settings.load_config()

    def written(self, cfg):
        settings.save_config(cfg)
        return json.loads(settings.CONFIG_PATH.read_text(encoding="utf-8"))


class TopsField(ConfigSandbox):
    def test_default_is_empty(self):
        self.assertEqual(Config().top_mm, {})

    def test_round_trip(self):
        cfg = Config(top_mm=dict(TOPS))
        self.assertEqual(self.written(cfg)["top_mm"], TOPS)
        self.assertEqual(self.read(self.written(cfg)).top_mm, TOPS)

    def test_number_like_string_becomes_float(self):
        cfg = self.read({"version": 3, "top_mm": {"DP-2": "4.98"}})
        self.assertEqual(cfg.top_mm, {"DP-2": 4.98})

    def test_negative_offset_is_kept(self):
        """Нормализация вычитанием минимума делает базу произвольной."""
        cfg = self.read({"version": 3, "top_mm": {"DP-2": -10.5}})
        self.assertEqual(cfg.top_mm, {"DP-2": -10.5})

    def test_non_numeric_names_the_key(self):
        with self.assertRaises(ValueError) as ctx:
            self.read({"version": 3, "top_mm": {"DP-2": "пять"}})
        text = str(ctx.exception)
        self.assertIn("top_mm", text)
        self.assertIn("DP-2", text)

    def test_infinite_is_rejected(self):
        for bad in ("Infinity", "-Infinity", "NaN"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                # json принимает эти литералы, а миллиметры из них не получаются
                self.read(json.loads('{"version": 3, "top_mm": {"DP-2": %s}}' % bad))

    def test_container_must_be_a_mapping(self):
        with self.assertRaises(ValueError) as ctx:
            self.read({"version": 3, "top_mm": [1, 2]})
        self.assertIn("top_mm", str(ctx.exception))

    def test_absent_key_stays_empty(self):
        self.assertEqual(self.read({"version": 3}).top_mm, {})

    def test_only_known_fields_are_written(self):
        """Так приложение и теряло чужие ключи: поэтому top_mm обязан быть полем."""
        data = self.written(Config(bezels={"DP-2": 5.0}))
        self.assertNotIn("bezel_mm", data)
        self.assertIn("top_mm", data)


if __name__ == "__main__":
    unittest.main()
