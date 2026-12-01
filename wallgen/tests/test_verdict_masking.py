"""Вторая колонка красного по рецензии 8, §8.1: `outside_masked` вместо догадок о полях.

Опубликованные `outside` (круг 8 — 996 / 1163 / 2650 / 2519) остаются как есть: это «сколько
красного видит человек на экране вообще». Рядом печатается `outside_masked` — то же красное
вне маски стадии, но без строк ввода «фото»/«папка»: вчерашний разброс ±16 px был длиной
случайного имени temp-каталога в этих полях, а не поведением окна.

Застираемое множество измеряется по аллокациям виджетов (`get_allocation()` +
`translate_coordinates`) — та же механика, что у `stage_mask`, а не константа в файле:
иначе застирание само стало бы ещё одним непроверяемым числом. Живой стол, живой фон и
живой config.json не трогаются.
"""

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, Path(__file__).resolve().parents[1])

from PIL import Image  # noqa: E402

from tests.test_owner_edits_2911c import WindowCase  # noqa: E402

TOOL = Path(__file__).resolve().parents[1] / "tools" / "measure_verdict.py"
RED = (255, 107, 87)          # рамка непокрытой панели: проходит `is_red` и `edge`


def tool():
    """Прибор лежит в `tools/`, а не в пакете — поднимается по пути."""
    spec = importlib.util.spec_from_file_location("measure_verdict", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def write_png(path, spots, size=(60, 10)):
    img = Image.new("RGB", size, (0, 0, 0))
    for x, y in spots:
        img.putpixel((x, y), RED)
    img.save(str(path))
    return path


def pixels(png):
    img = Image.open(str(png)).convert("RGB")
    return img


class OutsideMasked(unittest.TestCase):
    """Счётчик: пиксели поля уходят из `outside_masked`, но остаются в `outside`."""

    def setUp(self):
        self.mv = tool()

    def red(self, mask, fields):
        with tempfile.TemporaryDirectory() as tmp:
            # (5,3) — внутри маски стадии; (27,3) и (38,3) — вне маски, но в поле;
            # (55,3) — вне всего.
            png = write_png(Path(tmp) / "x.png", [(5, 3), (27, 3), (38, 3), (55, 3)])
            return self.mv.red_split(png, mask, fields)

    def test_field_pixels_leave_outside_masked_but_stay_in_outside(self):
        got = self.red([(0, 0, 20, 10)], [(25, 0, 40, 10)])
        self.assertEqual(got["edge"], 1, f"внутри маски что-то поехало: {got}")
        self.assertEqual(got["outside"], 3, f"published-колонка изменилась: {got}")
        self.assertEqual(got["outside_masked"], 1, f"поле не застирано: {got}")

    def test_without_the_fields_argument_the_columns_agree(self):
        got = self.red([(0, 0, 20, 10)], None)
        self.assertEqual(got["outside"], got["outside_masked"])

    def test_the_frame_is_counted_even_without_a_stage_mask(self):
        got = self.red(None, [(25, 0, 40, 10)])
        self.assertEqual(got["outside"], 4)
        self.assertEqual(got["outside_masked"], 2, f"поля не отделены при пустой маске: {got}")

    def test_a_rect_outside_the_image_changes_nothing(self):
        got = self.red([(0, 0, 20, 10)], [(500, 500, 520, 520)])
        self.assertEqual(got["outside"], got["outside_masked"], got)


class MaskedFrame(unittest.TestCase):
    """Тот же прямоугольник рисует и кадр для пакета — механика одна на оба числа."""

    def test_the_masked_copy_paints_only_the_given_rects(self):
        mv = tool()
        with tempfile.TemporaryDirectory() as tmp:
            src = write_png(Path(tmp) / "src.png", [(5, 3), (27, 3), (55, 3)], (60, 10))
            dst = Path(tmp) / "dst.png"
            mv.masked_copy(src, dst, [(25, 0, 40, 10)])
            self.assertTrue(dst.is_file(), "застиранного кадра нет")
            img = pixels(dst)
            self.assertEqual(img.size, (60, 10), "размер кадра поехал")
            self.assertEqual(img.getpixel((5, 3)), RED, "под полосой задето чужое")
            self.assertEqual(img.getpixel((55, 3)), RED, "правее полосы задето чужое")
            band = {img.getpixel((x, 3)) for x in range(25, 40)}
            self.assertEqual(len(band), 1, f"полоса не сплошная: {band}")
            self.assertNotIn(RED, band, "полоса не закрывает поле")


class FieldRectsAreMeasured(WindowCase):
    """Прямоугольники берутся у живых виджетов и следуют за их состоянием."""

    def test_the_two_path_fields_are_measured_from_their_allocations(self):
        mv = tool()
        self.pump(400)
        rects = mv.field_rects(self.win)
        self.assertEqual(len(rects), 2, f"прибор видит не оба поля: {rects}")
        for widget, rect in zip((self.win.slice_entry, self.win.folder_entry), rects):
            alloc = widget.get_allocation()
            ox, oy = widget.translate_coordinates(self.win, 0, 0)
            self.assertEqual(rect, (ox, oy, ox + alloc.width, oy + alloc.height),
                             f"прямоугольник {widget.get_name()} не из аллокации: {rect}")
            self.assertGreater(rect[2] - rect[0], 40, f"поле уже строки ввода: {rect}")
        self.assertNotEqual(rects[0][1], rects[1][1], "оба поля легли в одну полосу")

    def test_hiding_a_field_removes_only_its_rect(self):
        mv = tool()
        self.pump(400)
        self.assertEqual(len(mv.field_rects(self.win)), 2)
        self.win.slice_entry.hide()
        self.pump(400)
        rest = mv.field_rects(self.win)
        self.assertEqual(len(rest), 1, f"скрытое поле всё ещё застирается: {rest}")
        entry = self.win.folder_entry.get_allocation()
        self.assertEqual(rest[0][2] - rest[0][0], entry.width)

    def test_the_vault_rails_are_not_masked_because_they_are_hidden(self):
        mv = tool()
        self.pump(400)
        self.win.set_mode("library")
        self.pump(600)
        self.assertEqual(mv.field_rects(self.win), [],
                         "в WallVault рельса нет, а прямоугольники поля остались")

    def test_the_row_reports_the_rects_it_masked_with(self):
        mv = tool()
        self.pump(400)
        row = mv.row(self.win, "", "probe")
        self.assertIn("fields", row, "артефакт не печатает, чем застирано")
        self.assertEqual(row["fields"], mv.field_rects(self.win),
                         "в артефакт легли не те прямоугольники, что у виджетов")

    def test_the_row_records_the_rail_the_red_is_counted_in(self):
        """Расхождение `outside` между днями живёт в рельсе — значит, его геометрия
        обязана быть в артефакте, иначе причина остаётся словами, а не числом."""
        mv = tool()
        self.pump(400)
        row = mv.row(self.win, "", "probe")
        alloc = self.win.rail.get_allocation()
        ox, oy = self.win.rail.translate_coordinates(self.win, 0, 0)
        self.assertEqual(row["rail"], [ox, oy, ox + alloc.width, oy + alloc.height],
                         "геометрия рельса в артефакте не из аллокации")


class EnvTag(unittest.TestCase):
    """Геометрия прибора зависит от `HOME`: тема лежит в `~/.themes`, и в песочнице без
    неё шапка выходит на 2 px выше (замер 30.11: 47/735 против 49/731 при прочих равных).
    Значит, артефакт обязан печатать среду, в которой снято число, — иначе два прогона
    расходятся, а виноватым оказывается код окна.
    """

    def setUp(self):
        self.mv = tool()

    def test_the_tag_names_home_theme_and_theirs_resolution(self):
        tag = self.mv.env_tag()
        self.assertEqual(tag["home"], os.environ["HOME"], "HOME не тот, в котором искали тему")
        self.assertEqual(tag["gtk_theme_env"], os.environ.get("GTK_THEME", ""))
        self.assertIsInstance(tag["theme_name"], str)
        self.assertGreaterEqual(tag["theme_under_home"], 0)

    def gsettings_theme(self):
        """Независимый источник имени темы сеанса (просьба 2 рецензии 30.11, §6):
        dconf через CLI, а не тот же `Gtk.Settings`, из которого берёт прибор.
        Без него проверка — тождество: `expected` и `found` одно выражение."""
        try:
            got = subprocess.run(
                ["gsettings", "get", "org.gnome.desktop.interface", "gtk-theme"],
                capture_output=True, text=True, timeout=5).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
        return got.strip("'")

    def test_the_theme_dir_is_reported_as_found_or_missing(self):
        """Тема по имени может не найтись — именно это и сдвигает аллокации.

        Голой прогон без `DISPLAY` был красным `0 != 1` (замер 30.11): у прибора
        пустое имя защищено `found=False`, а тест склеивал `""` с путём и
        разрешал его в саму `~/.themes`. Теперь: пустое имя — явный пропуск,
        сверка — с независимым именем из gsettings; если GTK упал в фолбэк
        (`Yaru` под Xvfb без WM, замер 30.11), сравнивать геометрию не с чем —
        пропуск с причиной, а не красным.
        """
        tag = self.mv.env_tag()
        if not tag["theme_name"]:
            self.skipTest(f"без графической сессии имени темы нет: {tag}")
        session = self.gsettings_theme()
        if not session:
            self.skipTest("gsettings недоступен или отдал пустое имя")
        if session != tag["theme_name"]:
            self.skipTest(f"GTK в фолбэке: '{tag['theme_name']}' против сеансовой '{session}'")
        expected = any((Path(tag["home"]) / d / session).is_dir()
                       for d in (".themes", ".local/share/themes"))
        self.assertEqual(tag["theme_under_home"], int(expected),
                         f"размещение темы не совпало с проверкой: {tag} vs '{session}'")


if __name__ == "__main__":
    unittest.main()
