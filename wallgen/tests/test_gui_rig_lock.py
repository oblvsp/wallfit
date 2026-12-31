"""Замок GUI-тестов: окно чужого приложения не встаёт на столе владельца.

Слово владельца 31.12.2026 20:42: «Мы тесты, которые долбят GUI и мой рабочий стол на
hive не запускаем НИКОГДА». Пропуск по наличию `DISPLAY` от этого не спасает: на ноутбуке
владельца `:0` занят его же сессией, поэтому условие «нет дисплея — скип» там ложно, и
сьюты поднимают настоящие окна `WallStudio` прямо на его столе. Замер 31.12 20:37:
`./.preflight`, запущенный на hive, первой же стадией (`python: unittest`) начал сьюту
из 13 файлов с окнами; снят по команде в 20:41.

Отсюда замок из двух половин: тесты поднимают окно только при `WALLGEN_GUI_RIG=1`,
а `.preflight` без этой переменной отказывается идти в python-стадию громко, с текстом,
а не молча скипывает (иначе гейт стал бы ложно-зелёным).
"""

import os
import subprocess
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests._gui_rig import RIG_ENV, gui_rig_skip_reason, require_gui_rig  # noqa: E402

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WALLGEN = os.path.join(REPO, "wallgen")


class _Dummy(unittest.TestCase):
    __test__ = False    # помощник для require_gui_rig, в сьюту не входит

    def runTest(self):
        pass


class RigReasonTest(unittest.TestCase):
    def test_no_rig_variable_is_a_skip_even_with_display(self):
        env = {"DISPLAY": ":0", "WAYLAND_DISPLAY": ""}
        with mock.patch.dict(os.environ, env, clear=False):
            os.environ.pop(RIG_ENV, None)
            reason = gui_rig_skip_reason()
        self.assertIsNotNone(reason, "без переменной тест полез бы открывать окно")
        self.assertIn(RIG_ENV, reason, "в причине нет имени переменной — её не найдут")

    def test_rig_variable_without_display_is_still_a_skip(self):
        env = {RIG_ENV: "1"}
        with mock.patch.dict(os.environ, env, clear=False):
            os.environ.pop("DISPLAY", None)
            os.environ.pop("WAYLAND_DISPLAY", None)
            reason = gui_rig_skip_reason()
        self.assertIsNotNone(reason, "стенд без графической сессии не обязан проходить")
        self.assertIn("сессии", reason)

    def test_any_value_except_one_is_not_a_rig(self):
        for value in ("", "0", "yes", "true", " 1"):
            with mock.patch.dict(os.environ, {RIG_ENV: value, "DISPLAY": ":0"}, clear=False):
                self.assertIsNotNone(gui_rig_skip_reason(), f"значение {value!r} принято за стенд")

    def test_rig_variable_with_display_opens_the_gate(self):
        with mock.patch.dict(os.environ, {RIG_ENV: "1", "DISPLAY": ":0"}, clear=False):
            self.assertIsNone(gui_rig_skip_reason())

    def test_require_gui_rig_skips_the_case(self):
        case = _Dummy()
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(unittest.SkipTest) as ctx:
                require_gui_rig(case)
        self.assertIn(RIG_ENV, str(ctx.exception))


class SuiteBehaviourTest(unittest.TestCase):
    """Поведение самого прогона, а не только хелпера: редкий баг — это когда тест
    «скипается» только в модуле, а `unittest discover` всё равно открывает окно."""

    def run_unittest(self, module, env):
        return subprocess.run(
            [sys.executable, "-m", "unittest", module, "-v"],
            cwd=WALLGEN, env=env, capture_output=True, text=True, timeout=300,
        )

    def test_gui_module_without_rig_variable_skips_and_opens_nothing(self):
        env = dict(os.environ, DISPLAY=os.environ.get("DISPLAY", ":0"))
        env.pop(RIG_ENV, None)
        got = self.run_unittest("tests.test_app_activation", env)
        self.assertEqual(got.returncode, 0, f"прогон без переменной красным: {got.stderr[-800:]}")
        self.assertIn("skipped=4", got.stderr, f"окна не скипнуты: {got.stderr[-800:]}")
        self.assertNotIn("Traceback", got.stderr)

    def test_preflight_refuses_the_python_stage_off_the_rig(self):
        env = dict(os.environ)
        env.pop(RIG_ENV, None)
        env["PATH"] = "/usr/bin:/bin"          # cargo вне PATH: rust-стадии падают быстро
        env["HOME"] = "/nonexistent-preflight-home"
        log = os.path.join(os.environ.get("TMPDIR", "/tmp"), "preflight-lock-test.log")
        env["PREFLIGHT_LOG"] = log
        got = subprocess.run(["bash", os.path.join(REPO, ".preflight")],
                             cwd=REPO, env=env, capture_output=True, text=True, timeout=600)
        out = got.stdout + got.stderr
        self.assertNotEqual(got.returncode, 0, "гейт на не-стенде обязан падать, а не PASS")
        self.assertIn("ОТКАЗ", out, f"нет отказа python-стадии: {out[-800:]}")
        with open(log, encoding="utf-8", errors="replace") as fh:
            text = fh.read()
        self.assertNotIn("Ran ", text, "unittest всё равно исполнили — окна бы встали")


if __name__ == "__main__":
    unittest.main()
