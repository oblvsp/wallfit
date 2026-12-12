"""38 имён из §6.1 — проверка против таблицы, а не против кода."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import classic, engine, settings

MODERN = {
    "aurora": "СИЯНИЕ-01", "deepfield": "ПОЛЕ-07", "orbit": "ОРБИТА-12",
    "gridhorizon": "СЕТКА-04", "dune": "ГРЯДА-09", "rain": "ОСАДКИ-02",
    "marble": "ПРОЖИЛКИ-06", "mist": "СЛОЙ-03", "lattice": "РОМБ-08",
    "bokeh": "ПЯТНО-05", "ridge": "ХРЕБЕТ-10", "ripple": "ВОЛНА-11",
    "mesh": "МЕШ-13", "strata": "ПОРОДА-14", "topo": "ТОПО-15",
    "prism": "ГРАНЬ-16", "arcs": "АРКИ-17", "monolith": "СТОЛБ-18",
    "waves": "ЗЫБЬ-19", "zen": "ЭНСО-20",
}
CLASSIC = {
    "01-copper": "Медь", "02-raster": "Растровые полосы", "03-plasma": "Плазма",
    "04-fire": "Огонь", "05-starfield": "Звёздное поле", "06-tunnel": "Туннель",
    "07-rotozoom": "Ротозум", "08-twister": "Вихрь", "09-glenz": "Гленц",
    "10-boing": "Бойнг", "11-metaballs": "Метасферы", "12-xor": "Исключающее ИЛИ",
    "13-mandelbrot": "Мандельброт", "14-mode7": "Режим 7", "15-petscii": "PETSCII",
    "16-vectors": "Векторы", "17-vu": "Индикатор уровня",
    "18-palette": "Лестница палитры", "19-zx-clash": "Стычка на ZX",
    "20-copper-sky": "Медное небо",
}
PALETTE = {"v0": "V0 · Натив", "v1": "V1 · Мятный", "v2": "V2 · Сад", "v3": "V3 · Сумерки",
           "v4": "V4 · Норд", "v5": "V5 · Токио-ночь", "v6": "V6 · Грувбокс",
           "v7": "V7 · Каппучино"}


class Modern(unittest.TestCase):
    def test_twenty_titles(self):
        self.assertEqual({s: st.title for s, st in engine.STYLES.items()}, MODERN)

    def test_counts(self):
        """`styles_for()` в дереве нет: modern = `settings.ALL_STYLES` (`:27-41`),
        classic = `classic.CLASSIC_TITLES`, объединение = `settings.known_styles()` (`:46-50`).
        """
        self.assertEqual(len(settings.ALL_STYLES), 20)
        self.assertEqual(len(classic.CLASSIC_TITLES), 20)
        self.assertEqual(len(settings.known_styles()), 40)
        self.assertEqual(len(MODERN) + len(CLASSIC), 40)


class Classic(unittest.TestCase):
    def test_twenty_titles_and_unchanged_slugs(self):
        self.assertEqual({slug: title for slug, title, _t, _p in classic.PRESETS}, CLASSIC)
        self.assertEqual([slug for slug, _t, _tech, _p in classic.PRESETS],
                         sorted(CLASSIC, key=lambda s: int(s.split("-")[0])),
                         "числовой префикс = порядок показа, сортировка не менялась")


class PaletteFile(unittest.TestCase):
    """Палитр восемь; в меню — только название, полей-ярлыков и рекомендации в файле нет."""

    def _raw(self):
        return json.loads(
            (Path(__file__).resolve().parents[1] / "wallgen_app" / "palette.json")
            .read_text(encoding="utf-8"))

    def test_eight_variant_titles(self):
        raw = self._raw()
        self.assertEqual({k: v["title"] for k, v in raw["variants"].items()}, PALETTE)
        for v in raw["variants"].values():          # происхождение и лицензия не тронуты
            self.assertIn("license", v)
            self.assertEqual(len(v["tokens"]), 11)

    def test_no_tags_and_no_recommended(self):
        """Владелец 12.12: «оставь только названия палитр, без рекомендаций» —
        поля `tag` и `recommended` удалены из файла, а не скрыты в интерфейсе."""
        raw = self._raw()
        self.assertNotIn("recommended", raw)
        for slug, v in raw["variants"].items():
            self.assertNotIn("tag", v, slug)

    def test_variant_dataclass_has_no_tag(self):
        import dataclasses
        from wallgen_app import palettes
        fields = {f.name for f in dataclasses.fields(palettes.Variant)}
        self.assertNotIn("tag", fields)
        self.assertEqual(len(palettes.VARIANTS), len(PALETTE))

    def test_gui_menu_shows_palette_name_only(self):
        src = (Path(__file__).resolve().parents[1] / "wallgen_app" / "gui.py").read_text(
            encoding="utf-8")
        self.assertNotIn("var.tag", src, "меню палитр всё ещё склеивает тег с названием")
        line = next(l for l in src.splitlines() if "text = " in l and "var.title" in l)
        self.assertIn("var.title", line)


class Search(unittest.TestCase):
    def test_filter_matches_both_slug_and_title(self):
        src = (Path(__file__).resolve().parents[1] / "wallgen_app" / "gui.py").read_text(
            encoding="utf-8")
        # якорь `query not in` живёт и до, и после правки; якорь по `item.path.name.lower()`
        # из брифа исчезает вместе с самой заменяемой строкой, и тест падал бы уже зелёным
        line = next(l for l in src.splitlines() if "hay = f" in l)
        self.assertIn("item.style", line, "поиск не сравнивает запрос со слагом")


class Branding(unittest.TestCase):
    """Одно имя приложения: прежнего проекта в интерфейсе, меню и метаданных нет,
    версия читается из одного места."""

    SRC_SETS = (
        Path(__file__).resolve().parents[1] / "wallgen_app",
        Path(__file__).resolve().parents[1] / "tools",
        Path(__file__).resolve().parents[1] / "memory-bank",
    )
    PATTERNS = ("*.py", "*.py", "*.md")

    def _hits(self):
        hits = []
        for src, pattern in zip(self.SRC_SETS, self.PATTERNS):
            for path in sorted(src.glob(pattern)):
                for n, line in enumerate(
                        path.read_text(encoding="utf-8").splitlines(), 1):
                    if "MintRicing" in line:
                        hits.append(f"{path.relative_to(src.parent)}:{n}")
        return hits

    def test_no_mintricing_in_the_ui(self):
        self.assertEqual(self._hits(), [])

    def test_about_version_comes_from_one_place(self):
        from wallgen_app import __version__
        src = (self.SRC_SETS[0] / "gui.py").read_text(encoding="utf-8")
        self.assertIn("set_version(__version__)", src)
        self.assertNotIn('set_version("1.1")', src)
        self.assertEqual(__version__, "1.1",
                         "видимая пользователю строка не должна меняться")


if __name__ == "__main__":
    unittest.main()
