"""Адаптер обязан отдавать ровно то, что посчитал движок, а не своё мнение о столе."""

import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import wallfit

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"

STUB = """\
#!/bin/sh
case " $* " in
  *" --monitors "*) cat {monitors} ;;
  *) cat {live} ;;
esac
"""


def stub(tmp: Path, live: Path, monitors: Path) -> Path:
    """Заглушка бинаря: на probe --json отдаёт live, на --monitors — monitors."""
    path = tmp / "wallfit"
    path.write_text(STUB.format(live=live, monitors=monitors), encoding="utf-8")
    path.chmod(0o755)
    return path


def shifted_copy(tmp: Path) -> Path:
    """Копия фикстуры с мониторами, сдвинутыми по y на +16 (пара 211↔195 из R187)."""
    raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
    for m in raw["monitors"]:
        m["y"] = m["y"] + 16
    path = tmp / "stale-monitors.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


class ProbeThree(unittest.TestCase):
    def setUp(self):
        raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.raw = raw

    def test_canvas_and_panel_count(self):
        desk = wallfit.parse_desk(self.raw)
        self.assertEqual((desk.canvas_w, desk.canvas_h), (4024, 1920))
        self.assertEqual(len(desk.panels), 3)

    def test_panel_canvas_equals_engine_json(self):
        desk = wallfit.parse_desk(self.raw)
        by_name = {p.name: p for p in desk.panels}
        for panel in self.raw["desk"]["panels"]:
            p = by_name[panel["name"]]
            self.assertEqual(tuple(p.canvas), (
                panel["canvas"]["x"], panel["canvas"]["y"],
                panel["canvas"]["w"], panel["canvas"]["h"]))
            self.assertEqual(tuple(p.mm_rect), tuple(panel["mm_rect"]))

    def test_panel_scalars_come_from_monitors_array(self):
        """px_per_mm, bezel_mm и top_mm лежат в monitors[] и склеиваются по name."""
        desk = wallfit.parse_desk(self.raw)
        by_name = {m["name"]: m for m in self.raw["monitors"]}
        for p in desk.panels:
            src = by_name[p.name]
            self.assertEqual(p.bezel_mm, src["bezel_mm"])
            self.assertEqual(p.top_mm, src["top_mm"])
            self.assertEqual(p.px_per_mm, tuple(src["px_per_mm"]))


class MissingBinary(unittest.TestCase):
    def test_no_binary_is_a_plain_refusal(self):
        with unittest.mock.patch.dict(wallfit.os.environ, {"WALLFIT_BIN": "/nonexistent/wallfit"}):
            with self.assertRaises(wallfit.WallfitMissing) as ctx:
                wallfit.find_binary()
        self.assertIn("cargo build --release", str(ctx.exception))


class LayoutBridge(unittest.TestCase):
    """Мост wallfit.layout(): записи engine.Layout наполняются ответом движка."""

    def test_layout_bridge_fills_engine_records_from_probe(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            binpath = stub(tmp, FIXTURE, FIXTURE)
            env = {"WALLFIT_BIN": str(binpath), "WALLFIT_MONITORS": str(FIXTURE)}
            with unittest.mock.patch.dict(wallfit.os.environ, env):
                lay = wallfit.layout()
            self.assertEqual(lay.width, 4024)
            self.assertEqual({m.name for m in lay.monitors}, {"HDMI-0", "DP-2", "DP-5"})
            raw = json.loads(FIXTURE.read_text(encoding="utf-8"))
            self.assertEqual(lay.monitors[0].bezel_mm,
                             wallfit.parse_desk(raw).panels[0].bezel_mm)
            self.assertEqual(lay.as_dict()["desk"]["canvas"], {"w": 4024, "h": 1920})


class WriteLayout(unittest.TestCase):
    """Кнопка «переснять стол» обязана звать движок, а не рисовать своё мнение."""

    def test_probe_out_writes_the_file_and_returns_the_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            binpath = tmp / "wallfit"
            binpath.write_text("#!/bin/sh\nif [ \"$2\" = -o ]; then echo '{}' > \"$3\"; fi\n",
                               encoding="utf-8")
            binpath.chmod(0o755)
            out = tmp / "новое-раскладка.json"
            with unittest.mock.patch.dict(wallfit.os.environ, {"WALLFIT_BIN": str(binpath)}):
                got = wallfit.write_layout(out)
            self.assertEqual(got, out)
            self.assertTrue(out.is_file())

    def test_failure_leaves_no_file_and_names_the_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            binpath = tmp / "wallfit"
            binpath.write_text("#!/bin/sh\necho 'wallfit: xrandr не найден' >&2\nexit 7\n",
                               encoding="utf-8")
            binpath.chmod(0o755)
            out = tmp / "нет.json"
            with unittest.mock.patch.dict(wallfit.os.environ, {"WALLFIT_BIN": str(binpath)}):
                with self.assertRaises(wallfit.WallfitGeometry) as ctx:
                    wallfit.write_layout(out)
            self.assertFalse(out.exists())
        self.assertEqual(ctx.exception.rc, 7)
        self.assertIn("wallfit probe -o", str(ctx.exception))

    def test_default_path_is_the_live_layout_file(self):
        def pretend(args, *a, **kw):
            Path(args[2]).write_text("{}", encoding="utf-8")
            return (0, "", "")

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "живой.json"
            with unittest.mock.patch.object(wallfit, "_run", side_effect=pretend) as run:
                with unittest.mock.patch.object(wallfit, "monitors_file",
                                                return_value=out):
                    got = wallfit.write_layout()
            self.assertEqual(got, out)
            args = run.call_args[0][0]
            self.assertEqual(args[:2], ["probe", "-o"])
            self.assertTrue(args[2].startswith(str(out) + "."))
            self.assertTrue(args[2].endswith(".tmp"))


class StaleLayout(unittest.TestCase):
    def test_refusal_names_panel_and_pixels(self):
        declared = {"DP-2": (1024, 330), "HDMI-0": (0, 211), "DP-1": (2944, 0)}
        live = {"DP-2": (1024, 314), "HDMI-0": (0, 195), "DP-1": (2944, 0)}
        bad = wallfit.check_freshness(declared, live)
        self.assertEqual(len(bad), 2)
        self.assertTrue(any("DP-2" in line and "16 px" in line for line in bad))
        self.assertTrue(any("HDMI-0" in line and "16 px" in line for line in bad))

    def test_extra_live_monitor_is_also_a_refusal(self):
        self.assertEqual(
            len(wallfit.check_freshness({"DP-2": (0, 0)}, {"DP-2": (0, 0), "DP-1": (0, 0)})), 1)

    def test_probe_refuses_stale_file_and_tells_the_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stale = shifted_copy(tmp)
            binpath = stub(tmp, FIXTURE, FIXTURE)
            env = {"WALLFIT_BIN": str(binpath), "WALLFIT_MONITORS": str(stale)}
            with unittest.mock.patch.dict(wallfit.os.environ, env):
                with self.assertRaises(wallfit.WallfitGeometry) as ctx:
                    wallfit.probe()
                with self.assertRaises(wallfit.WallfitGeometry):
                    wallfit.layout()
        text = str(ctx.exception)
        self.assertIn("16 px", text)
        self.assertIn("wallfit probe -o", text)     # сообщение обязано давать команду пересъёмки
        self.assertEqual(ctx.exception.rc, 4)

    def test_missing_layout_file_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            binpath = stub(tmp, FIXTURE, FIXTURE)
            absent = tmp / "no-such-monitors.json"
            env = {"WALLFIT_BIN": str(binpath), "WALLFIT_MONITORS": str(absent)}
            with unittest.mock.patch.dict(wallfit.os.environ, env):
                with self.assertRaises(wallfit.WallfitGeometry) as ctx:
                    wallfit.probe()
        self.assertEqual(ctx.exception.rc, 4)
        self.assertIn(str(absent), str(ctx.exception))
