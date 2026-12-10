"""CLI wallai: план пишет jobs.jsonl, статус печатает числа, pack отдаёт rc за отказы."""

import json
import os
import sys
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tests.test_slicer import EnvCase  # noqa: E402
from wallgen_app import ai, cli  # noqa: E402

PROMPTS = """{"id": 1, "slug": "sun-disc-dawn", "panel": "L", "prompt": "left panel of a three-panel triptych"}
{"id": 1, "slug": "sun-disc-dawn", "panel": "C", "prompt": "center panel of a three-panel triptych"}
{"id": 1, "slug": "sun-disc-dawn", "panel": "R", "prompt": "right panel of a three-panel triptych"}
"""


class AiCli(EnvCase):
    def setUp(self):
        super().setUp()
        self.prompts = self.tmp / "prompts.jsonl"
        self.prompts.write_text(PROMPTS, encoding="utf-8")
        patcher = unittest.mock.patch.object(cli, "load_config", return_value=self.cfg)
        patcher.start()
        self.addCleanup(patcher.stop)

    def ctl(self, *argv):
        with self.env(self.echo):
            return cli.main(["ai", *argv])

    def test_plan_then_status(self):
        with unittest.mock.patch("builtins.print") as out:
            self.assertEqual(self.ctl("plan", "--from", str(self.prompts), "--batch", "t1"), 0)
            self.assertIn("6 вызовов", out.call_args[0][0])
        with unittest.mock.patch("builtins.print") as out:
            self.assertEqual(self.ctl("status", "--batch", "t1"), 0)
            self.assertIn("не запускалось 6", out.call_args[0][0])
        self.assertEqual(len(ai.read_jobs(ai.batch_dir(self.cfg, "t1") / "jobs.jsonl")), 6)

    def test_status_json_carries_the_folder(self):
        self.ctl("plan", "--from", str(self.prompts), "--batch", "t1")
        with unittest.mock.patch("builtins.print") as out:
            self.assertEqual(self.ctl("status", "--batch", "t1", "--json"), 0)
        got = json.loads(out.call_args[0][0])
        self.assertEqual((got["jobs"], got["missing"], got["ok"]), (6, 6, 0))
        self.assertTrue(Path(got["dir"]).is_dir())

    def test_path_prints_the_folder_for_scripts(self):
        with unittest.mock.patch("builtins.print") as out:
            self.assertEqual(self.ctl("path", "ai", "t1"), 0)
        self.assertEqual(Path(out.call_args[0][0]), self.cfg.wall_path / "ai" / "t1")

    def test_bad_batch_name_refuses_with_words_not_traceback(self):
        with unittest.mock.patch("sys.stderr.write") as err:
            self.assertEqual(self.ctl("status", "--batch", "../escape"), 1)
        self.assertIn("некорректное имя пакета", "".join(c[0][0] for c in err.call_args_list))

    def test_pack_without_frames_reports_in_stderr(self):
        self.ctl("plan", "--from", str(self.prompts), "--batch", "t9")
        with unittest.mock.patch("sys.stderr.write") as err:
            self.assertEqual(self.ctl("pack", "--batch", "t9"), 1)
        self.assertIn("нет ни одного готового кадра",
                      "".join(c[0][0] for c in err.call_args_list))

    def test_broken_prompt_source_is_a_one_line_refusal(self):
        bad = self.tmp / "bad.jsonl"
        bad.write_text('{"id": 1, "slug": "x", "panel": "Z", "prompt": "p"}\n', encoding="utf-8")
        with unittest.mock.patch("sys.stderr.write") as err:
            self.assertEqual(self.ctl("plan", "--from", str(bad), "--batch", "t3"), 1)
        self.assertIn("неизвестная панель", "".join(c[0][0] for c in err.call_args_list))

    def test_absent_prompt_file_is_named_in_the_refusal(self):
        with unittest.mock.patch("sys.stderr.write") as err:
            self.assertEqual(self.ctl("plan", "--from", str(self.tmp / "нет"), "--batch", "t3"), 1)
        self.assertIn("нет файла промптов", "".join(c[0][0] for c in err.call_args_list))


if __name__ == "__main__":
    unittest.main()
