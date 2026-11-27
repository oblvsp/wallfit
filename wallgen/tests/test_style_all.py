"""`wallgenctl generate --style all` берёт стили режима из конфига.

Прежняя строка `list(ALL_STYLES)` разворачивала modern-слоги всегда, и в classic
первым же стилем ловила «неизвестный классический пресет: aurora».
"""

import contextlib
import io
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import classic, cli, engine, service
from wallgen_app.settings import ALL_STYLES, Config


def _fake_generate(record):
    def generate(cfg, style, **kwargs):
        record.append((cfg.mode, style))
        return {"elapsed": 0.0, "size": 0, "path": "/dev/null",
                "metrics": {"mean": 0.0, "p95": 0.0}}
    return generate


class StyleAll(unittest.TestCase):
    def setUp(self):
        self.seen = []
        for obj, name in ((service, "generate"), (cli, "load_config")):
            self.addCleanup(setattr, obj, name, getattr(obj, name))
        service.generate = _fake_generate(self.seen)

    def run_all(self, mode):
        cli.load_config = lambda: Config(mode=mode)
        with contextlib.redirect_stdout(io.StringIO()):
            return cli.main(["generate", "--style", "all"])

    def test_modern_mode_gives_fourteen_styles(self):
        self.assertEqual(self.run_all("modern"), 0)
        self.assertEqual([s for _m, s in self.seen], list(ALL_STYLES))

    def test_classic_mode_twenty_presets_in_order(self):
        self.assertEqual(self.run_all("classic"), 0)
        self.assertEqual([s for _m, s in self.seen], list(classic.CLASSIC_TITLES))
        self.assertEqual(self.seen[0][1], "01-copper")
        self.assertEqual(len(self.seen), 20)

    def test_named_style_passes_through(self):
        cli.load_config = lambda: Config(mode="classic")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["generate", "--style", "07-rotozoom"]), 0)
        self.assertEqual([s for _m, s in self.seen], ["07-rotozoom"])

    def test_cli_has_no_second_style_list(self):
        """Список один на режим: `styles_for()`, а не параллельный кортеж в CLI."""
        src = (Path(__file__).resolve().parents[1] / "wallgen_app" / "cli.py").read_text(
            encoding="utf-8")
        self.assertNotIn("ALL_STYLES", src)
        self.assertEqual(list(service.styles_for("modern")), list(engine.STYLES))


if __name__ == "__main__":
    unittest.main()
