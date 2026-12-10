"""Оркестрация: путь пакета, выбор ref вместо base, отказ без плана, dry-run ничего не пишет."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image

from tests.test_slicer import EnvCase  # noqa: E402
from wallgen_app import ai, wallfit  # noqa: E402

PROMPTS = """{"id": 1, "slug": "sun-disc-dawn", "panel": "L", "prompt": "left panel of a three-panel triptych"}
{"id": 1, "slug": "sun-disc-dawn", "panel": "C", "prompt": "center panel of a three-panel triptych"}
{"id": 1, "slug": "sun-disc-dawn", "panel": "R", "prompt": "right panel of a three-panel triptych"}
"""
SIZES = {"L": (1024, 1280), "C": (1920, 1080), "R": (1080, 1920)}
FRAME = {"L": (1824, 2272), "C": (2720, 1536), "R": (1152, 2048)}


class BatchCase(EnvCase):
    def setUp(self):
        super().setUp()
        self.prompts = self.tmp / "prompts.jsonl"
        self.prompts.write_text(PROMPTS, encoding="utf-8")

    def plan(self):
        return ai.make_plan(self.cfg, self.prompts, "t1", SIZES)[1].parent

    def fill(self, batch: Path, panels=("L", "C", "R"), stage="ref"):
        rows = []
        for key in panels:
            for st in (["base", "ref"] if stage in ("both", "ref") else [stage]):
                name = f"f01{key}-{st}.jpg"
                path = batch / "raw" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                with Image.new("RGB", FRAME[key], (10, 20, 30)) as im:
                    im.save(path, "JPEG", quality=95)
                blob = path.read_bytes()
                rows.append({"job": f"f01{key}-{st}", "status": "ok",
                             "src": f"https://gc.cdn.giga.chat/{name}",
                             "sha256": __import__("hashlib").sha256(blob).hexdigest(),
                             "w": FRAME[key][0], "h": FRAME[key][1], "bytes": len(blob),
                             "ts": 1, "ms": 1, "reason": "", "attempt": 1})
        (batch / "manifest.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


class MakePlan(BatchCase):
    def test_batch_dir_is_under_the_wall_folder(self):
        self.assertEqual(ai.batch_dir(self.cfg, "t1"), self.cfg.wall_path / "ai" / "t1")

    def test_junky_batch_name_is_refused(self):
        for bad in ("", "..", "a/b", "a b", "a\\b"):
            with self.subTest(batch=bad), self.assertRaises(ai.AiPlanError):
                ai.batch_dir(self.cfg, bad)

    def test_make_plan_writes_jobs_next_to_nothing_else(self):
        jobs, out = ai.make_plan(self.cfg, self.prompts, "t1", SIZES)
        self.assertEqual(len(jobs), 6)
        self.assertEqual(out, ai.batch_dir(self.cfg, "t1") / "jobs.jsonl")
        self.assertEqual(ai.read_jobs(out), jobs)

    def test_prompt_source_must_exist(self):
        with self.assertRaises(ai.AiPlanError):
            ai.make_plan(self.cfg, self.tmp / "нет.jsonl", "t1", SIZES)

    def test_status_without_plan_is_all_missing(self):
        got = ai.package_status(self.cfg, "чужой")
        self.assertEqual(got["jobs"], 0)
        self.assertIn("dir", got)


class Pack(BatchCase):
    """Все три теста идут под `env(self.echo)`: без заглушки `wallfit.probe()` лезет на живой стол."""

    def test_ref_wins_over_base(self):
        batch = self.plan()
        self.fill(batch)
        with self.env(self.echo):
            scenes = ai.scene_sources(batch, ai.read_jobs(batch / "jobs.jsonl"),
                                      ai.read_manifest(batch / "manifest.jsonl"))
        self.assertEqual({p: v.stem for p, v in scenes[1].items()},
                         {"L": "f01L-ref", "C": "f01C-ref", "R": "f01R-ref"})

    def test_fixture_desk_has_the_sizes_the_frames_expect(self):
        batch = self.plan()
        self.fill(batch)
        with self.env(self.echo):
            self.assertEqual(ai.desk_sizes(wallfit.probe()), SIZES)

    def test_incomplete_scene_never_reaches_the_canvas(self):
        batch = self.plan()
        self.fill(batch, panels=("L", "C"))
        scenes = ai.scene_sources(batch, ai.read_jobs(batch / "jobs.jsonl"),
                                  ai.read_manifest(batch / "manifest.jsonl"))
        self.assertEqual(scenes, {})

    def test_pack_batch_builds_one_png(self):
        batch = self.plan()
        self.fill(batch)
        with self.env(self.echo):
            lines, failed = ai.pack_batch(self.cfg, "t1", wallfit.probe())
        self.assertEqual(failed, 0)
        self.assertEqual(len(lines), 1)
        self.assertIn("f01", lines[0])
        self.assertEqual(len(list(self.cfg.sliced_path.glob("ai-t1-f01-*.png"))), 1)

    def test_only_selects_scenes(self):
        batch = self.plan()
        self.fill(batch)
        with self.env(self.echo):
            lines, _ = ai.pack_batch(self.cfg, "t1", wallfit.probe(), only={2})
        self.assertEqual(lines, [])

    def test_dry_run_writes_nothing(self):
        batch = self.plan()
        self.fill(batch)
        with self.env(self.echo):
            lines, failed = ai.pack_batch(self.cfg, "t1", wallfit.probe(), dry=True)
        self.assertEqual((len(lines), failed), (1, 0))
        self.assertFalse(self.cfg.sliced_path.exists() and
                         list(self.cfg.sliced_path.glob("*.png")))


if __name__ == "__main__":
    unittest.main()
