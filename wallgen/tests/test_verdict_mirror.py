"""Вердикт движка в окне: строка `rc`, гейка кнопки, тумблеры слоёв и таблица «что видно».

Единственный источник правды — `tools/wallfit-desk.html`: `missing()` (509),
`summary()` (780), `rcOf()` (971), `statusText()` (987), `renderStatus()` (1001),
`renderRead()` (1052), секция `слои` (285). Класс `Mockup` сторожит сами литералы
макета, `VerdictMath` — порт в `deskview.py`, `Window*` — что окно им руководствуется.

Числа ожидаемых строк посчитаны по формулам макета на фикстуре `probe-three.json`
(стол 1203×530 мм, плотнейший монитор 3.792593 px/мм), а не списаны с кода.
Живой стол, живой фон и живой config.json не трогаются.
"""

import os
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, Path(__file__).resolve().parents[1])

from wallgen_app import deskview, gui  # noqa: E402

from tests.test_deskview import live_desk  # noqa: E402
from tests.test_owner_edits_2811b import css_rule, html  # noqa: E402
from tests.test_owner_edits_2911c import WindowCase  # noqa: E402

DESK = live_desk()
NEWLINE = chr(10)
PAGES_WALLFIT = tuple(gui.PAGES[0][1])


def case_cover():
    """2560×1440 в режиме cover: стол накрыт, апскейл 1.782 — законный."""
    crop = deskview.fit_cover(DESK, 2560, 1440)
    return crop, 2560, 1440, "muscle.jpg"


def case_gap():
    """Масштаб 0.5 мм/px, кадр сдвинут: у HDMI-0 справа не хватает 23 мм."""
    return deskview.CropView(0.5, 200.0, 100.0), 2560, 1440, "muscle.jpg"


def case_small():
    """1600×900 в cover: стол накрыт весь, но апскейл 2.852× за потолком 2.00×."""
    crop = deskview.fit_cover(DESK, 1600, 900)
    return crop, 1600, 900, "узкий.jpg"


def js_fn(src, name):
    """Тело функции макета от объявления до строки `}` на том же уровне."""
    tail = src[src.index(name):]
    return tail[: tail.index(NEWLINE + "}" + NEWLINE)]


def js_rows(src, start):
    """Массив литералов от `start` до первой `];`."""
    tail = src[src.index(start):]
    return tail[: tail.index("];")]


class Mockup(unittest.TestCase):
    """Сторож макета: строки, которыми руководствуется порт, должны в нём остаться.

    Проверки идут через `assertTrue(... in ...)`, а не `assertIn`: иначе падение
    печатает весь HTML (240 КиБ на тест) вместо одного слова.
    """

    def test_the_status_line_and_the_empty_state(self):
        src = html()
        self.assertTrue('<span id="rc">rc — кадр не загружен</span>' in src,
                        "пустое состояние строки состояния в макете переписано")
        body = js_fn(src, "function statusText(sum)")
        for literal in ('${rc ? "файла на диске нет" : "файл пишется"}',
                        " · вне кадра ${(sum.outsideShare * 100).toFixed(1)} %",
                        "${sum.mmPerPx.toFixed(6)} мм/px",
                        "`апскейл ${sum.upscale.toFixed(2)}× > 2.00× (--allow-upscale)`",
                        "`стол вне кадра: ${sides}`",
                        "mm.toFixed(1)} мм"):
            self.assertTrue(literal in body, f"макет больше не печатает {literal!r}")

    def test_the_button_follows_the_same_judge(self):
        body = js_fn(html(), "function renderStatus(sum)")
        for literal in ("btn.disabled = rc !== 0;",
                        'btn.title = !S.img ? "кадр не загружен"',
                        '"rc 8: на этом масштабе '
                        'файла нет — '
                        'кнопка не сохраняет"',
                        "при rc 8 кнопка выключена"):
            self.assertTrue(literal in body, f"макет больше не печатает {literal!r}")

    def test_the_layers_section_holds_two_toggles(self):
        src = html()
        block = re.search("<h2>слои</h2>.*?</section>", src, re.S)
        self.assertIsNotNone(block, "в макете нет секции «слои»")
        markup = block.group(0)
        for literal in ('<button id="tCut" class="on"', '<button id="tLab" class="on"',
                        "tog('cut')", "tog('labels')"):
            self.assertTrue(literal in markup, f"в секции «слои» нет {literal!r}")

    def test_the_read_table_block_carries_no_heading(self):
        src = html()
        block = re.search(r'<section>\s*<table id="read"></table>\s*</section>', src)
        self.assertIsNotNone(block, "макет дал заголовок блоку таблицы — подписи секций съехали")

    def test_the_mockup_puts_the_truncated_cell_into_a_tooltip(self):
        """`td { text-overflow:ellipsis }` + `tdV.title = tdV.textContent` (1044, 1076)."""
        src = html()
        self.assertIn("text-overflow:ellipsis", css_rule(src, "td"),
                      "макет перестал обрезывать значение таблицы")
        self.assertEqual(src.count("tdV.title = tdV.textContent;"), 2,
                         "макет перестал прятать полное значение в подсказку")

    def test_the_read_table_names_seven_rows_in_order(self):
        rows = js_rows(html(), "const rows = [")
        self.assertEqual(re.findall(r'^\s*\["([^"]+)"', rows, re.M),
                         ["апскейл", "источник",
                          "вне кадра", "обрезать",
                          "пропуск", "вердикт",
                          "кадр"])

    def test_the_empty_table_holds_one_row(self):
        src = html()
        body = src[src.index("function renderRead(sum)"):src.index("const rows = [")]
        for literal in ('tdK.textContent = "кадр"',
                        'tdV.textContent = "не загружен"'):
            self.assertTrue(literal in body, f"пустое состояние таблицы изменено: {literal!r}")

    def test_the_frames_and_the_hatch_are_colored_by_cover(self):
        draw = js_fn(html(), "function draw()")
        for literal in ('p.covered ? "#4ec27f" : "#ff6b57"',
                        "mask(c => hatch(c), mmR, [photo])",
                        "if (S.show.cut)",
                        "if (S.show.labels)",
                        'coverLabel(p, ": ", 0)'):
            self.assertTrue(literal in draw, f"макет больше не рисует {literal!r}")
        self.assertTrue("const tol = 0.5 * mmPerPx" in html(),
                        "допуск в полпикселя в missing() переписан")


class VerdictMath(unittest.TestCase):
    """Порт `missing` / `summary` / `rcOf` / `statusText` / `renderRead` в чистую модуль-геометрию."""

    def test_missing_reports_the_sides_that_stick_out_in_mm(self):
        crop, w, h, _ = case_gap()
        plan = deskview.panel_plan(DESK, crop, w, h)
        by_name = {p.name: p for p in plan}
        self.assertEqual([p.name for p in plan if not p.covered], ["HDMI-0"])
        self.assertEqual(by_name["DP-5"].missing, ())
        self.assertEqual([(s, round(mm, 6)) for s, mm in by_name["HDMI-0"].missing],
                         [("right", 23.0)])

    def test_the_half_pixel_tolerance_is_the_same_door_as_the_cli(self):
        # Кадр ушёл влево на четверть пикселя — это ещё «накрыто», на три четверти — отказ.
        crop = deskview.CropView(0.5, -0.25, 0.0)
        self.assertEqual([p.name for p in deskview.panel_plan(DESK, crop, 2560, 1440)
                          if not p.covered], [])
        crop = deskview.CropView(0.5, -0.75, 0.0)
        self.assertEqual([p.name for p in deskview.panel_plan(DESK, crop, 2560, 1440)
                          if not p.covered], ["DP-5"])

    def test_summary_counts_the_desk_outside_the_frame(self):
        crop, w, h, _ = case_gap()
        sum_ = deskview.summary(DESK, crop, w, h)
        # Дырка 46 px × 1060 px от стола 2406×1060 и от кадра 2560×1440 — целые числа,
        # доли считаются по ним, а не списываются с кода.
        self.assertAlmostEqual(sum_.outside_share, 46 * 1060 / (2406 * 1060), places=12)
        self.assertAlmostEqual(sum_.cut_share, (2560 * 1440 - 2360 * 1060) / (2560 * 1440),
                               places=12)
        self.assertEqual(sum_.sides, (("right", 23.0),))
        self.assertEqual(sum_.stamp, (2406, 1060))
        self.assertAlmostEqual(sum_.upscale, 1.8962962963, places=6)

    def test_the_stamp_rounds_up_like_the_cli_canvas(self):
        crop, w, h, _ = case_cover()
        self.assertEqual(deskview.summary(DESK, crop, w, h).stamp, (2560, 1128))

    def test_rc_is_zero_only_when_the_desk_is_covered_and_the_source_is_big_enough(self):
        for name, args, want in (("cover", case_cover(), 0),
                                 ("gap", case_gap(), 8),
                                 ("small", case_small(), 8)):
            with self.subTest(case=name):
                crop, w, h, _ = args
                self.assertEqual(deskview.rc_of(deskview.summary(DESK, crop, w, h)), want)

    def test_the_refusal_still_agrees_with_the_verdict(self):
        for name, args in (("cover", case_cover()), ("gap", case_gap()), ("small", case_small())):
            with self.subTest(case=name):
                crop, w, h, _ = args
                sum_ = deskview.summary(DESK, crop, w, h)
                self.assertEqual(bool(deskview.rc_of(sum_)),
                                 deskview.refuses(DESK, crop, w, h),
                                 "`refuses` и `rc_of` разошлись — в окне два судьи")

    def test_status_text_of_a_covering_frame(self):
        crop, w, h, _ = case_cover()
        self.assertEqual(
            deskview.status_text(deskview.summary(DESK, crop, w, h)),
            "rc 0 · файл пишется · стол накрыт · вне кадра 0.0 % · 0.469922 мм/px")

    def test_status_text_never_prints_negative_zero(self):
        # Сумма площадей даёт −1.6e-16: макет печатал «вне кадра -0.0 %».
        crop, w, h, _ = case_cover()
        sum_ = deskview.summary(DESK, crop, w, h)
        self.assertLess(sum_.outside_share, 0.0)
        self.assertIn("вне кадра 0.0 %", deskview.status_text(sum_))

    def test_status_text_of_a_desk_sticking_out_of_the_frame(self):
        crop, w, h, _ = case_gap()
        self.assertEqual(
            deskview.status_text(deskview.summary(DESK, crop, w, h)),
            "rc 8 · файла на диске нет · стол вне кадра: right 23.0 мм · "
            "вне кадра 1.9 % · 0.500000 мм/px")

    def test_status_text_of_a_source_below_the_upscale_ceiling(self):
        crop, w, h, _ = case_small()
        self.assertEqual(
            deskview.status_text(deskview.summary(DESK, crop, w, h)),
            "rc 8 · файла на диске нет · апскейл 2.85× > 2.00× (--allow-upscale) · "
            "вне кадра 0.0 % · 0.751875 мм/px")

    def test_the_read_table_rows_of_a_covering_frame(self):
        crop, w, h, name = case_cover()
        rows = deskview.read_rows(deskview.summary(DESK, crop, w, h), w, h, name)
        self.assertEqual([k for k, _, _ in rows],
                         ["апскейл", "источник", "вне кадра", "обрезать",
                          "пропуск", "вердикт", "кадр"])
        got = {k: (v, cls) for k, v, cls in rows}
        self.assertEqual(got["апскейл"], ("1.782", ""))
        self.assertEqual(got["источник"], ("2560x1128 px", ""))
        self.assertEqual(got["вне кадра"], ("0.0 % стола", "good"))
        self.assertEqual(got["обрезать"], ("21.7 % кадра", ""))
        self.assertEqual(got["пропуск"], ("нет", ""))
        self.assertEqual(got["вердикт"], ("стол накрывается кадром", "good"))
        self.assertEqual(got["кадр"], ("2560x1440 px · muscle.jpg", ""))

    def test_the_read_table_rows_when_the_desk_sticks_out(self):
        crop, w, h, name = case_gap()
        got = dict((k, (v, cls)) for k, v, cls in
                   deskview.read_rows(deskview.summary(DESK, crop, w, h), w, h, name))
        self.assertEqual(got["вне кадра"], ("1.9 % стола", "bad"))
        self.assertEqual(got["пропуск"], ("right 23 мм", ""))
        self.assertEqual(got["вердикт"], ("rc 8 — HDMI-0", "bad"))
        self.assertEqual(got["обрезать"], ("32.1 % кадра", ""))

    def test_the_upscale_row_carries_the_verdict_only_over_the_ceiling(self):
        crop, w, h, name = case_small()
        got = dict((k, (v, cls)) for k, v, cls in
                   deskview.read_rows(deskview.summary(DESK, crop, w, h), w, h, name))
        self.assertEqual(got["апскейл"], ("2.852 · rc 8", "bad"))
        # Правка 29.11 (рецензия 7, §3.2): панели накрыты, но отказ есть — и «вердикт»
        # обязан назвать ту дверь, которая сработала, а не rester зелёным.
        self.assertEqual(got["вердикт"], ("rc 8 — апскейл 2.85× > 2.00×", "bad"))

    def test_cover_label_matches_the_cli_wording(self):
        crop, w, h, _ = case_gap()
        by_name = {p.name: p for p in deskview.panel_plan(DESK, crop, w, h)}
        self.assertEqual(deskview.cover_label(by_name["DP-2"], ": ", 0), "covered")
        self.assertEqual(deskview.cover_label(by_name["HDMI-0"], ": ", 0),
                         "вне кадра: right 23")
        self.assertEqual(deskview.cover_label(by_name["HDMI-0"], ": ", 1) + " мм",
                         "вне кадра: right 23.0 мм")


class WindowLayers(WindowCase):
    """Секция «слои»: два тумблера, по умолчанию включены, управляют стадией."""

    def test_the_rail_has_the_layers_section_after_the_desk(self):
        # Макет: заголовок есть у трёх секций, блок таблицы (306) — без `<h2>`.
        self.assertEqual(
            [title for key, title in PAGES_WALLFIT], ["кадр", "стол", "слои", ""])
        first = self.win.sections["read"].get_children()[0]
        self.assertIsInstance(first, self.Gtk.Grid, "блоку таблицы вернули заголовок")
        self.assertTrue(self.win.cut_toggle.get_active(), "вуаль «отрежется» должна быть включена")
        self.assertTrue(self.win.labels_toggle.get_active(), "подписи по умолчанию включены")
        self.assertEqual(self.win.cut_toggle.get_label(), "обрезать")
        self.assertEqual(self.win.labels_toggle.get_label(), "подписи")

    def test_an_active_toggle_carries_the_on_class(self):
        """`button.on` (171): зелёная обводка у включённого тумблера, не у выключенного."""
        self.assertTrue("button.on" in gui.CSS, "класс `on` в теме окна не описан")
        for btn in (self.win.cut_toggle, self.win.labels_toggle):
            self.assertTrue(btn.get_style_context().has_class("on"),
                            f"тумблер {btn.get_label()!r} включён, но не подсвечен")
            btn.set_active(False)
            self.assertFalse(btn.get_style_context().has_class("on"),
                             f"тумблер {btn.get_label()!r} остался зелёным после выключения")
            btn.set_active(True)
            self.assertTrue(btn.get_style_context().has_class("on"))

    def test_a_toggle_redraws_the_stage(self):
        seen = []
        self.win.stage.queue_draw = lambda: seen.append(1)
        for toggle in (self.win.cut_toggle, self.win.labels_toggle):
            toggle.set_active(not toggle.get_active())
            self.pump(60)
            self.assertTrue(seen, f"тумблер {toggle.get_label()!r} не перерисовывает стадию")
            self.assertFalse(toggle.get_active())


class WindowVerdict(WindowCase):
    """Строка состояния, гейка кнопки и таблица — один судья на всё окно."""

    EMPTY_RC = "rc — кадр не загружен"

    def setUp(self):
        super().setUp()
        self.win.set_mode("wallfit")
        self.desk = live_desk()
        self.win.desk = self.desk
        self.win._current_desk = lambda: self.desk
        self.win._apply_verdict()

    def load(self, w, h):
        from gi.repository import GdkPixbuf

        path = Path(self.tmp.name) / "muscle.png"
        pix = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, False, 8, w, h)
        pix.savev(str(path), "png", [], [])
        # тот же путь, что и у человека: поле «фото» задаёт предпросмотр и масштаб
        self.win.slice_fields["mm_per_px"].set_text("")
        self.win.slice_entry.set_text(str(path))
        self.pump(400)
        self.win._repaint()
        self.pump(200)
        return path

    def test_without_a_frame_the_status_and_the_button_are_empty(self):
        self.assertEqual(self.win.verdict_label.get_text(), self.EMPTY_RC)
        self.assertFalse(self.win.slice_run_btn.get_sensitive(),
                         "без кадра WallSlice сохраняет нечего")
        self.assertEqual(self.win.slice_run_btn.get_tooltip_text(), "кадр не загружен")

    def test_a_covering_frame_turns_the_button_on(self):
        self.load(2304, 1024)
        text = self.win.verdict_label.get_text()
        self.assertTrue(text.startswith("rc 0 · "), f"строка: {text!r}")
        self.assertIn("стол накрыт", text)
        self.assertIn("мм/px", text)
        self.assertTrue(self.win.verdict_label.get_style_context().has_class("good"))
        self.assertTrue(self.win.slice_run_btn.get_sensitive())
        self.assertIn("сохранить PNG", self.win.slice_run_btn.get_tooltip_text())

    def test_a_small_source_disables_the_button_and_says_why(self):
        self.load(640, 400)
        text = self.win.verdict_label.get_text()
        self.assertTrue(text.startswith("rc 8 · "), f"строка: {text!r}")
        self.assertIn("апскейл", text)
        self.assertIn("(--allow-upscale)", text)
        self.assertTrue(self.win.verdict_label.get_style_context().has_class("bad"))
        self.assertFalse(self.win.slice_run_btn.get_sensitive())
        self.assertEqual(self.win.slice_run_btn.get_tooltip_text(),
                         "rc 8: на этом масштабе файла нет — кнопка не сохраняет")
        self.assertIn("при rc 8 кнопка выключена", self.win.save_note.get_text())

    def test_a_field_alone_moves_the_verdict(self):
        """`mm/px` и `фокус` зовут перерисовку сами: в макете поле — `oninput=render()`.

        Без этого окно врёт между правками: замер 29.11 показал кадр 2304×1024 с
        `mm_per_px=0.5` и `focus=1,0.5` как «rc 0 · файл пишется» и живую `WallSlice`;
        настоящий rc 8 появлялся только после соседнего тумблера.
        """
        self.load(2304, 1024)
        self.assertTrue(self.win.slice_run_btn.get_sensitive(), "до правки поля — rc 0")
        self.win.slice_fields["mm_per_px"].set_text("0.5")
        self.win.slice_fields["focus"].set_text("1,0.5")
        self.pump(300)
        text = self.win.verdict_label.get_text()
        self.assertIn("rc 8", text, f"вердикт не догнал поле масштаба: {text!r}")
        self.assertFalse(self.win.slice_run_btn.get_sensitive(),
                         "WallSlice осталась живой при rc 8 из поля")
        rows = dict(self.win.read_rows())
        self.assertIn("rc 8", rows["вердикт"], f"таблица отстала: {rows['вердикт']}")

    def test_the_read_cells_carry_their_full_text_as_a_tooltip(self):
        """`tdV.title = tdV.textContent` (1044, 1076): усечённое значение лежит в подсказке."""
        self.load(2304, 1024)
        for key, value in self.win.read_rows():
            with self.subTest(row=key):
                self.assertEqual(self.win.read_cells[key].get_tooltip_text(), value)

    def test_the_verdict_outranks_the_desk_size(self):
        """Ряд не хватает на всех: место режет `.k`, а не причину rc 8.

        В макете при нехватке ширины `flex-wrap` уносит `.k` на вторую строку
        (пересъёмка рецензента 7: перенос стоит +16 px высоты полосы и 0 px
        всем минимумам). Второй ряд окне запрещён минимумом колонки стадии,
        поэтому приоритет задан капом: `dsize` — `max_width_chars = 14` и
        `ellipsize = END`, вердикт — `ellipsize = MIDDLE`, то есть и причина
        `rc 8` в начале, и ось в конце обрезанного ряда остаются читаемыми.

        Ширину окна проверка не закрепляет: Muffin отдаёт её не по запросу
        (`tools/probe_statusrow.py`, 29.11: на 1400 окно осталось 1150, в
        прогоне полного гейта — 960×800 против запрошенного 1150×940). Ряд
        вместо этого вызывается к нужной ширине напрямую (`size_allocate`):
        при 420 px вердикт и габарит получают по 94 px, и это предел делёжки —
        габарит не берёт больше вердикта. Что именно видно глазами на 94 px,
        API не проверяется: `Pango.Layout.get_text()` при обрезке возвращает
        исходную строку целиком (замер 29.11: 118 символов против 118),
        многоточие появляется только при отрисовке. Это снимок
        `tools/measure_verdict.py`, здесь — механизм.
        """
        from gi.repository import Pango

        self.load(2304, 1024)
        self.win.slice_fields["mm_per_px"].set_text("0.5")
        self.win.slice_fields["focus"].set_text("1,0.5")
        self.assertTrue(
            self.wait(lambda: "rc 8" in self.win.verdict_label.get_text(), 12000),
            f"кадр не загружен, ряд меряется на пустом вердикте "
            f"({self.win.verdict_label.get_text()!r}): {self.layout_state(self.win)}")
        row = self.win.verdict_label.get_parent()
        box = row.get_allocation()
        box.width = 420                       # заведомо не хватает на всех
        row.size_allocate(box)
        rc = self.win.verdict_label
        ds = self.win.dsize_label
        self.assertGreaterEqual(
            rc.get_allocated_width(), ds.get_allocated_width(),
            f"на узком ряде габарит стола взял больше вердикта: "
            f"rc {rc.get_allocated_width()} px против {ds.get_allocated_width()} px "
            f"при ряде 420 px")
        self.assertLessEqual(
            ds.get_allocated_width(), ds.get_preferred_width()[1] + 1,
            f"габарит стола вылез за свой кап: аллокация {ds.get_allocated_width()} px "
            f"при запросе {ds.get_preferred_width()[1]} px")
        self.assertGreaterEqual(
            rc.get_preferred_width()[1], 2 * ds.get_preferred_width()[1],
            f"ряд просит для вердикта меньше, чем вдвое больше габарита — кап не спасает: "
            f"{rc.get_preferred_width()[1]} px против {ds.get_preferred_width()[1]} px")
        self.assertEqual(ds.get_max_width_chars(), 14,
                         "кап `.k` съехал — обрезка пойдёт по вердикту")
        self.assertEqual(ds.get_ellipsize(), Pango.EllipsizeMode.END,
                         "габарит без обрезки с конца вытесняет вердикт из ряда")
        self.assertEqual(rc.get_ellipsize(), Pango.EllipsizeMode.MIDDLE,
                         "вердикт режется одним концом — «rc 8» или ось исчезнет из ряда")

    def test_the_read_table_prints_the_seven_numbers(self):
        self.load(2304, 1024)
        got = {key: value for key, value in self.win.read_rows()}
        self.assertEqual(sorted(got), sorted(["апскейл", "источник", "вне кадра", "обрезать",
                                              "пропуск", "вердикт", "кадр"]))
        self.assertEqual(got["вердикт"], "стол накрывается кадром")
        self.assertEqual(got["кадр"], "2304x1024 px · muscle.png")

    def test_the_table_falls_back_to_one_row_without_a_frame(self):
        got = self.win.read_rows()
        self.assertEqual(got, [("кадр", "не загружен")])

    def test_the_cut_door_and_the_frame_door(self):
        """Двери `renderStatus`: прогон выключает кнопку при любом кадре, кадр — нет.

        Накрывающий кадр включил кнопку; смена складки посреди `wallfit fit` обязана
        оставить её выключенной и вернуть, только когда прогон закончился.
        """
        self.load(2304, 1024)
        self.assertTrue(self.win.slice_run_btn.get_sensitive())
        self.win._slicing = True
        self.win._apply_mode()
        self.assertFalse(self.win.slice_run_btn.get_sensitive(),
                         "раскладка вернула кнопку нарезки посреди прогона")
        self.win._slicing = False
        self.win._apply_mode()
        self.assertTrue(self.win.slice_run_btn.get_sensitive())

    def test_the_status_is_one_line(self):
        """`#status` (329) — flex-строка: второй ряд поднимал минимум колонки стадии."""
        from tests.test_window_sizing import _walk

        self.assertEqual(len(self.win.status_strip.get_children()), 1,
                         "полоса состояния снова в два ряда")
        self.assertIs(self.win.verdict_label.get_parent(),
                      self.win.dsize_label.get_parent())
        self.assertIs(self.win.status_label.get_parent(),
                      self.win.verdict_label.get_parent())

    def test_the_row_order_matches_the_mockup(self):
        """`#status` (329–331): `rc` → `.k` → последняя строка.

        Порядок — не косметика: GTK срезает ширину в первую очередь с конца ряда,
        и вердикт третьим ярлыком терял причину rc 8 раньше «сейчас: …».
        """
        row = self.win.verdict_label.get_parent()
        kids = row.get_children()
        place = {name: kids.index(getattr(self.win, name))
                 for name in ("verdict_label", "dsize_label", "status_label")}
        self.assertNotIn(-1, list(place.values()), f"ярлыки не в ряду: {place}")
        self.assertLess(place["verdict_label"], place["dsize_label"],
                        f"вердикт идёт после габарита стола: {place}")
        self.assertLess(place["dsize_label"], place["status_label"],
                        f"строка состояния стоит перед вердиктом: {place}")


class SourceOfTruth(unittest.TestCase):
    """Портируемые формулы живут в `deskview.py`, а `gui.py` остаётся обёрткой."""

    def test_the_window_does_not_recompute_the_verdict(self):
        src = Path(gui.__file__).read_text(encoding="utf-8")
        for pattern in ("0.0001", "· вне кадра", "стол вне кадра:"):
            self.assertNotIn(pattern, src,
                               f"`gui.py` снова считает вердикт сам: {pattern}")

    def test_the_mockup_literals_are_not_hardcoded_twice(self):
        src = Path(gui.__file__).read_text(encoding="utf-8")
        self.assertNotIn("файла на диске нет", src)
        self.assertNotIn("кнопка не сохраняет", src)
        self.assertNotIn("стол накрывается кадром", src)


if __name__ == "__main__":
    unittest.main()
