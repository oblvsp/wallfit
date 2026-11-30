"""Конфиг доходит до рендера: полотно и стол приходят из движка, а не из xrandr."""

import dataclasses
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import engine, service, wallfit
from wallgen_app.settings import Config

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"


class StubBinary(unittest.TestCase):
    """Весь геометрующий путь — через подставной wallfit, живого стола тест не касается."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="wallgen-test-")
        self.addCleanup(tmp.cleanup)
        self.bin = Path(tmp.name) / "wallfit"
        self.bin.write_text(
            "#!/bin/sh\n" f"cat {FIXTURE}\n", encoding="utf-8")
        self.bin.chmod(0o755)
        for name, value in (("WALLFIT_BIN", str(self.bin)),
                            ("WALLFIT_MONITORS", str(FIXTURE))):
            patch = mock.patch.dict(wallfit.os.environ, {name: value})
            patch.start()
            self.addCleanup(patch.stop)
        self.cfg = Config(wall_dir=tmp.name)


class DefaultLayoutPath(unittest.TestCase):
    """Дефолт обязан уважать `XDG_DATA_HOME`: иначе песочница прогона читает снимок авторской
    машины. Причина правки — не «путь лежал в личной папке» (в `8227b67^` он уже был
    `~/.local/share/wallgen-app/`), а то, что переменная окружения игнорировалась совсем.
    """

    def test_default_snapshot_lives_in_the_app_data_dir(self):
        xdg = os.environ.get("XDG_DATA_HOME", "")
        data = Path(xdg) if xdg.startswith("/") else Path.home() / ".local" / "share"
        self.assertEqual(wallfit.LAYOUT_JSON,
                         data / "wallgen-app" / "live-layout.json")


class LayoutFor(StubBinary):
    def test_layout_comes_from_the_engine_json(self):
        layout = service.layout_for(self.cfg)
        self.assertEqual(layout.width, 4024)
        self.assertEqual({m.name for m in layout.monitors}, {"HDMI-0", "DP-2", "DP-5"})
        self.assertEqual(layout.desk.width_mm, 1203.0)      # из фикстуры probe --json

    def test_layout_no_longer_carries_bezels_or_tops(self):
        """Второй копии рамок и верхов в python нет (§2): полей просто не существует."""
        names = {f.name for f in dataclasses.fields(engine.Layout)}
        self.assertEqual(names, {"width", "height", "monitors", "desk"})


class GenerateTakesLayout(StubBinary):
    def test_generate_without_explicit_layout(self):
        seen = {}

        class Stop(Exception):
            pass

        def spy(style, seed, out_path, layout=None, comfort=True):
            seen["layout"] = layout
            raise Stop

        with mock.patch.object(service, "render", spy):
            with self.assertRaises(Stop):
                service.generate(self.cfg, "dune", seed=1)
        self.assertIsNotNone(seen["layout"], "генерация осталась без полотна из движка")
        self.assertEqual(seen["layout"].width, 4024)
