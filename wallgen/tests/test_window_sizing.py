"""Окно wallgen-gui = одноэкранная раскладка `tools/wallfit-desk.html`.

Границы выведены из снимка стола 27.11.2026: узкая панель 1024 px (DP-5), самая
низкая 1080 px (DP-2), strut нижней панели Cinnamon съедает ~41 px, тень CSD —
ещё ~52 px. До правки 27.11 окно имело `minimum size: 1124 by 1299` и не влезало
ни в одну панель; теперь здесь проверяется и то, что окно влезает, и то, что оно
устроено как оболочка: рельс слева, стадия справа, статус под стадией, без
страниц и без модальных окон инструментов.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wallgen_app import deskview  # noqa: E402

# 960 = 1024 (ширина узкой DP-5) − 52 (тень CSD),
# 980 ≈ 1080 (высота DP-2) − 41 (strut нижней панели) − 52 (тень CSD).
MAX_MIN_WIDTH = 960
MAX_MIN_HEIGHT = 980

# Порядок секций = порядок `<h2>` в макете: кадр (263), стол (281), слои (286), затем
# блок таблицы без заголовка (306), и дальше страницы генерации. Секции `ai` в
# макете нет и не было — блок «AI» прижил только в GTK и снят 12.12.
SECTIONS = ("frame", "desk", "layers", "read", "generate")


def _gtk():
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gio, Gtk  # noqa: F401
    except Exception:
        return None
    return Gio, Gtk


def _walk(widget, Gtk):
    yield widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            yield from _walk(child, Gtk)


def _has(widget, cls, Gtk, inside=None):
    """Есть ли виджет такого класса в дереве (опционально — только в `inside`)."""
    root = inside if inside is not None else widget
    return any(isinstance(w, cls) for w in _walk(root, Gtk))


class OneScreenTest(unittest.TestCase):
    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        mods = _gtk()
        if mods is None:
            self.skipTest("нет PyGObject/Gtk 3.0")
        self.Gio, self.Gtk = mods
        from wallgen_app import gui

        self.gui = gui

    def make_window(self):
        """Окно строится в do_activate: вне запущенного приложения GTK ругается."""
        OneScreenTest.seq += 1
        holder = {}

        app = self.Gtk.Application(
            application_id=f"ru.wallgen.test.layout{OneScreenTest.seq}",
            flags=self.Gio.ApplicationFlags.NON_UNIQUE,
        )

        def on_activate(active_app):
            win = self.gui.MainWindow(active_app)
            win.show_all()
            holder["win"] = win
            active_app.quit()

        app.connect("activate", on_activate)
        app.run([])
        self.addCleanup(holder["win"].destroy)
        return holder["win"]

    # ---------------------------------------------------------- структура

    def test_the_pages_have_no_switcher_bar(self):
        """Переключатель — кнопка режима в шапке: полоска вкладок отняла бы высоту рельса."""
        win = self.make_window()
        self.assertIsInstance(win.pages, self.Gtk.Stack)
        self.assertFalse(_has(win, self.Gtk.StackSwitcher, self.Gtk))

    def test_header_holds_the_title_and_two_buttons(self):
        """Оболочка вообще без шапки: в окне от неё — title, кнопка режима и меню."""
        win = self.make_window()
        bar = win.header
        self.assertIsInstance(bar, self.Gtk.HeaderBar)
        self.assertIsNone(bar.get_custom_title(),
                          "свой виджет в custom_title вытесняет заголовок окна")
        self.assertIn(win.menu_btn, bar.get_children())
        self.assertIsInstance(win.menu_btn, self.Gtk.MenuButton)
        self.assertIn(win.mode_btn, bar.get_children())

    def test_rail_sections_and_their_order(self):
        """Порядок панелей инструментов задан, а не выпадает из dict."""
        win = self.make_window()
        self.assertEqual(tuple(win.sections), SECTIONS)
        for key, box in win.sections.items():
            with self.subTest(section=key):
                self.assertTrue(_has(box, self.Gtk.Label, self.Gtk), f"{key} пустая")

    def test_the_rail_asks_no_more_than_the_shell_gives_it(self):
        """`grid-template-columns:340px` (макет, строка 55): рельс обязан влезать в 340.

        Живой снимок 28.11 показал обратное: `set_size_request` — только пол, а
        поля просили 468 px, и рельс растягивался до ширины содержимого.
        """
        win = self.make_window()
        self.assertLessEqual(win.rail.get_preferred_width()[0], deskview.RAIL_W,
                             "рельс шире, чем обещает макет")

    def test_a_filled_desk_table_does_not_widen_the_rail(self):
        """Тот же тест на наполненных таблицах: пустая модель ширины не задаёт.

        Строка стола («DP-5 · 270×340 мм · 1024×1280 px · рамка 5 · верх 269 мм»)
        и имя обоя длиннее рельса; в макете они обрезаны многоточием
        (`td { text-overflow:ellipsis }`), а не раздвигают колонку.
        """
        win = self.make_window()
        win.desk_store.append(["DP-5 · 270×340 мм · 1024×1280 px · рамка 5 · верх 269 мм"])
        win.lib_store.append(["2026-11-28-modern-длинное-имя-провайдера-ab12cd34.png", None])
        self.assertLessEqual(win.rail.get_preferred_width()[0], deskview.RAIL_W,
                             "таблицы раздвинули рельс за 340 px")

    def test_rail_is_the_shell_width_and_only_the_page_scrolls(self):
        """Развёрнутый рельс = `340px`; прокручивается страница режима, а не каркас окна.

        Проверяется связка: `rail_scroll` сидит внутри рельса, его первый ребёнок —
        стек страниц. Замер 28.11 на живом окне показал цену связки: когда скролл
        повисает на чём-то ещё, за край уезжают то поля, то кнопки.
        """
        win = self.make_window()
        win._apply_layout(1400, 900)
        self.assertEqual(win.rail.get_size_request()[0], deskview.RAIL_W)
        self.assertIsInstance(win.rail_scroll, self.Gtk.ScrolledWindow)
        self.assertIs(win.rail_scroll.get_child().get_children()[0], win.pages)
        self.assertIs(win.rail_scroll.get_parent(), win.rail)
        self.assertTrue(win.rail_scroll.get_vexpand())

    def test_stage_is_an_expanding_drawing_area(self):
        win = self.make_window()
        self.assertIsInstance(win.stage, self.Gtk.DrawingArea)
        self.assertTrue(win.stage.get_hexpand() and win.stage.get_vexpand())
        # Минимум стадии — полоса из CSS, а не содержимое: именно так прежнее
        # окно вырастало до 1299 px и не влезало ни в одну панель.
        self.assertEqual(win.stage.get_size_request()[1], deskview.STAGE_MIN_H)
        # Под стадией лег второй ряд — статус (60 px) и дека (66 px при замере
        # 28.11.2026, всего с двумя разрывами по 10 px колонка просит 326 px).
        # Дека — транспорт, а не второй холст: своей полосы стадии ей не положено.
        self.assertLess(win.deck.get_preferred_size()[0].height, deskview.STAGE_MIN_H)
        self.assertLessEqual(win.stage_column.get_preferred_size()[0].height, 340)

    def test_status_strip_sits_under_the_stage(self):
        win = self.make_window()
        kids = win.stage_column.get_children()
        self.assertIn(win.stage, kids)
        self.assertIn(win.status_strip, kids)
        self.assertLess(kids.index(win.stage), kids.index(win.status_strip))

    def test_the_shell_status_is_text_not_a_table(self):
        """`#status` в оболочке — три текстовых span; таблица живёт в рельсе."""
        win = self.make_window()
        self.assertFalse(_has(win.status_strip, self.Gtk.TreeView, self.Gtk),
                         "в полосе под стадией завелась таблица")
        self.assertIn(win.status_label, _walk(win.status_strip, self.Gtk))

    def test_the_desk_table_is_one_column_and_shows_mm_with_px(self):
        """Стол в рельсе = таблица `td.v`: мм, пиксели, рамка и верх — в одной колонке."""
        win = self.make_window()
        tables = [w for w in _walk(win.sections["desk"], self.Gtk)
                  if isinstance(w, self.Gtk.TreeView)]
        self.assertEqual(len(tables), 1)
        self.assertEqual(len(tables[0].get_columns()), 1)

    def test_the_library_is_a_single_column_table(self):
        win = self.make_window()
        self.assertTrue(_has(win.lib_box, self.Gtk.TreeView, self.Gtk))
        self.assertEqual(len(win.lib_view.get_columns()), 1)

    def test_cutting_photo_lives_in_the_rail_not_in_a_dialog(self):
        """Модалка с полями = то, от чего оболочка ушла: поля видны всегда."""
        win = self.make_window()
        self.assertFalse(hasattr(win, "_slicer_dialog"))
        in_frame = list(_walk(win.sections["frame"], self.Gtk))
        self.assertIn(win.slice_entry, in_frame)
        self.assertTrue(any(isinstance(w, self.Gtk.Entry) for w in in_frame))

    def test_the_cutting_caption_names_the_section_not_a_dialog(self):
        """Подпись над полями не обещает диалог: модалки в оболочке больше нет."""
        win = self.make_window()
        texts = [w.get_text() for w in _walk(win.sections["frame"], self.Gtk)
                 if isinstance(w, self.Gtk.Label) and w.get_text()]
        joined = " ".join(texts).lower()
        self.assertNotIn("диалог", joined, "секция «кадр» всё ещё ссылается на диалог")
        self.assertIn("поля", joined, "подпись не называет то, что под ней стоит")

    def test_the_rail_starts_filled(self):
        """Стиль и палитра подписаны сразу: наполнение только после смены = регрессия."""
        from wallgen_app import service

        win = self.make_window()
        first = next(iter(service.styles_for(win.cfg.mode)))
        self.assertEqual(win.style_combo.get_active_id(), first)
        self.assertTrue(win.palette_menu.get_label(), "меню палитры без подписи")

    # ------------------------------------------------------------- складка

    def test_wide_window_splits_horizontally(self):
        win = self.make_window()
        win._apply_layout(1400, 900)
        self.assertEqual(win.root.get_orientation(), self.Gtk.Orientation.HORIZONTAL)

    def test_narrow_window_folds_the_rail_above_the_stage(self):
        """На портретных панелях (1024 и 1080 px) складка — штатный режим."""
        win = self.make_window()
        win._apply_layout(1024, 1280)
        self.assertEqual(win.root.get_orientation(), self.Gtk.Orientation.VERTICAL)
        kids = win.root.get_children()
        self.assertIs(kids[0], win.rail)
        self.assertEqual(win.rail.get_size_request()[0], -1)

    def test_folded_rail_gets_a_third_and_the_stage_the_rest(self):
        win = self.make_window()
        win._apply_layout(1000, 900)
        self.assertEqual(win.rail.get_size_request()[1], deskview.rail_height(900))
        self.assertEqual(win.stage_column.get_size_request()[1], -1)
        self.assertTrue(win.stage_column.get_vexpand())

    def test_a_folded_window_can_be_shrunk(self):
        """Запрос рельса следует за высотой: иначе окно нельзя уменьшить.

        Прежняя раскладка просила у стадии 2/3 текущей высоты — минимум окна
        совпадал с его размером, и окно нельзя было вернуть с максимизации.
        """
        win = self.make_window()
        win._apply_layout(1000, 900)
        before = win.stage_column.get_preferred_size()[0].height
        win._apply_layout(1000, 400)
        self.assertEqual(win.rail.get_size_request()[1], deskview.rail_height(400))
        self.assertLessEqual(before, deskview.STAGE_MIN_H + 200)

    def test_the_band_holds_only_the_mode_page(self):
        """В полосе складки больше ничего нет: библиотека ушла в список шапки (п. 1).

        Прежний закреплённый внизу список отнимал 210 px из 299 px полосы, и полям
        режима оставалось две строки; скролл страницы при этом высоты не просит.
        """
        win = self.make_window()
        win._apply_layout(1000, 900)
        self.assertEqual(win.rail.get_children(), [win.rail_scroll])
        self.assertEqual(win.rail_scroll.get_size_request()[1], -1)

    def test_layout_switches_back_once_the_window_is_wide_again(self):
        win = self.make_window()
        win._apply_layout(1000, 900)
        win._apply_layout(1400, 900)
        self.assertEqual(win.root.get_orientation(), self.Gtk.Orientation.HORIZONTAL)
        self.assertEqual(win.rail.get_size_request()[0], deskview.RAIL_W)
        self.assertEqual(win.rail.get_size_request()[1], -1)

    # ------------------------------------------------------------ размеры

    def test_min_size_fits_the_smallest_panel(self):
        win = self.make_window()
        minimum = win.get_preferred_size()[0]
        self.assertLessEqual(minimum.width, MAX_MIN_WIDTH,
                             f"минимальная ширина окна {minimum.width} px не влезает в DP-5")
        self.assertLessEqual(minimum.height, MAX_MIN_HEIGHT,
                             f"минимальная высота окна {minimum.height} px не влезает в DP-2")

    def test_folded_branch_is_reachable_at_the_minimum_width(self):
        """Если минимум окна больше точки складки, пользователю она не видна никогда."""
        width, height = self.gui.MainWindow.MIN_SIZE
        self.assertLessEqual(width, deskview.FOLD_MAX_W)
        self.assertGreaterEqual(height, deskview.STAGE_MIN_H)

    def test_default_size_fits_the_narrowest_panel(self):
        win = self.make_window()
        width, height = win.get_default_size()
        self.assertLessEqual(width, MAX_MIN_WIDTH, "стартовая ширина не влезает в DP-5")
        self.assertLessEqual(height, MAX_MIN_HEIGHT, "стартовая высота не влезает в DP-2")


if __name__ == "__main__":
    unittest.main()
