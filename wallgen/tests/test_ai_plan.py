"""План пакета WallAI: пропорция из геометрии, альтернативный промпт, детерминизм."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import ai

SIZES = {"L": (1024, 1280), "C": (1920, 1080), "R": (1080, 1920)}
PROMPTS = [
    {"id": 1, "slug": "sun-disc-dawn", "panel": "L",
     "prompt": "Minimalist flat wallpaper, left panel of a three-panel triptych."},
    {"id": 1, "slug": "sun-disc-dawn", "panel": "C",
     "prompt": "Minimalist flat wallpaper, center panel of a three-panel triptych."},
    {"id": 1, "slug": "sun-disc-dawn", "panel": "R",
     "prompt": "Minimalist flat wallpaper, right panel of a three-panel triptych."},
]


class Ratio(unittest.TestCase):
    def test_monitor_sizes_become_the_ratios_we_ask_for(self):
        self.assertEqual(ai.ratio_of(1024, 1280), "4:5")
        self.assertEqual(ai.ratio_of(1920, 1080), "16:9")
        self.assertEqual(ai.ratio_of(1080, 1920), "9:16")

    def test_ratio_text_names_the_number(self):
        self.assertIn("4:5", ai.ratio_tail("4:5"))
        self.assertTrue(ai.ratio_tail("16:9").startswith(" Горизонтальный"))
        self.assertTrue(ai.ratio_tail("9:16").startswith(" Вертикальный"))


class Plan(unittest.TestCase):
    def jobs(self, **kw):
        return ai.plan_jobs(PROMPTS, SIZES, **kw)

    def test_every_prompt_gets_base_and_ref(self):
        self.assertEqual({j.job for j in self.jobs()},
                         {"f01L-base", "f01L-ref", "f01C-base", "f01C-ref",
                          "f01R-base", "f01R-ref"})

    def test_ratio_follows_the_panel_geometry(self):
        self.assertEqual({j.ratio for j in self.jobs() if j.panel == "L"}, {"4:5"})
        self.assertEqual({j.ratio for j in self.jobs() if j.panel == "C"}, {"16:9"})

    def test_ref_stage_attaches_its_own_base(self):
        ref = next(j for j in self.jobs() if j.job == "f01L-ref")
        self.assertEqual(ref.attach, "raw/f01L-base.jpg")
        self.assertEqual(ref.out, "raw/f01L-ref.jpg")

    def test_base_prompt_ends_with_the_ratio_sentence(self):
        base = next(j for j in self.jobs() if j.job == "f01C-base")
        self.assertTrue(base.prompt.endswith(ai.ratio_tail("16:9")))
        self.assertIn("Minimalist flat wallpaper", base.prompt)

    def test_ref_prompt_is_the_archive_edit_instruction(self):
        ref = next(j for j in self.jobs() if j.job == "f01C-ref")
        self.assertIn("Keep the exact same composition", ref.prompt)
        self.assertIn("Remove any grain", ref.prompt)

    def test_alt_prompt_drops_the_words_the_filter_complained_about(self):
        base = next(j for j in self.jobs() if j.job == "f01C-base")
        self.assertNotIn("triptych", base.prompt_alt.lower())
        self.assertNotIn("center panel", base.prompt_alt.lower())
        self.assertIn("Minimalist flat wallpaper", base.prompt_alt)

    def test_limit_counts_scenarios_not_rows(self):
        self.assertEqual(len(self.jobs(limit=1)), 6)

    def test_unknown_panel_is_refused(self):
        bad = PROMPTS + [{"id": 2, "slug": "x", "panel": "Z", "prompt": "p"}]
        with self.assertRaises(ai.AiPlanError):
            ai.plan_jobs(bad, SIZES)

    def test_empty_prompt_is_refused(self):
        with self.assertRaises(ai.AiPlanError):
            ai.plan_jobs([{"id": 1, "slug": "x", "panel": "L", "prompt": "  "}], SIZES)

    def test_missing_panel_refuses_the_scene(self):
        with self.assertRaises(ai.AiPlanError) as ctx:
            ai.plan_jobs(PROMPTS[:2], SIZES)
        self.assertIn("нет панели R", str(ctx.exception))

    def test_plan_is_deterministic(self):
        self.assertEqual(self.jobs(), self.jobs())


class RoundTrip(unittest.TestCase):
    def test_jobs_survive_a_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "jobs.jsonl"
            jobs = ai.plan_jobs(PROMPTS, SIZES)
            ai.write_jobs(path, jobs)
            self.assertEqual(ai.read_jobs(path), jobs)
            self.assertEqual(len(path.read_text(encoding="utf-8").splitlines()), 6)


if __name__ == "__main__":
    unittest.main()
