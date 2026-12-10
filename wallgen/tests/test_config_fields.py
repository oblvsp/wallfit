"""Ни одно выжившее поле Config не должно остаться без места: осиротевшая настройка —
это тот же класс дефекта, что потеря top_mm при записи конфига (R183)."""

import dataclasses
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app.settings import Config

GUI = Path(__file__).resolve().parents[1] / "wallgen_app" / "gui.py"
README = Path(__file__).resolve().parents[1] / "README.md"

WIDGET = {                      # поле -> имя виджета, которое обязано быть в gui.py
    "regenerate": "regen_check",
    "keep": "keep_spin",
    "styles": "style_checks",
    "mode": "mode_combo",
    "palette": "palette_menu",
    "comfort": "comfort_check",
    "bezels": "bezel_spins",
    "ai_provider": "ai_provider_entry",
    "ai_model": "ai_model_entry",
    "ai_prompt": "ai_prompt_entry",
    "ai_size": "ai_size_entry",
    "ai_batch": "ai_batch_entry",
    "ai_prompts": "ai_prompts_entry",
}
READ_ONLY = {"top_mm"}          # печать через _tops_summary, поля ввода нет
DOCUMENTED = {"version", "wall_dir", "generated_subdir"}


class Orphans(unittest.TestCase):
    def setUp(self):
        self.fields = {f.name for f in dataclasses.fields(Config)}

    def test_field_split_is_seven_plus_one_plus_three_plus_six(self):
        self.assertEqual(len(self.fields), 17)
        self.assertEqual(self.fields, set(WIDGET) | READ_ONLY | DOCUMENTED)

    def test_every_widget_field_has_a_widget(self):
        src = GUI.read_text(encoding="utf-8")
        missing = [f"{k}:{v}" for k, v in WIDGET.items() if f"self.{v}" not in src]
        self.assertEqual(missing, [])

    def test_read_only_field_is_printed(self):
        src = GUI.read_text(encoding="utf-8")
        self.assertIn("def _tops_summary", src)
        self.assertIn("_tops_summary(", src)

    def test_documented_fields_are_listed_in_readme(self):
        text = README.read_text(encoding="utf-8") if README.exists() else ""
        for name in DOCUMENTED:
            self.assertIn(name, text, f"{name} не помянут в README как вне-GUI")

    def test_no_field_of_state_leaks_into_config(self):
        self.assertNotIn("last_tick", self.fields)
