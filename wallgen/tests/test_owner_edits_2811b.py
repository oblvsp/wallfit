"""Шесть правок владельца от 28.11.2026 (вечер) + транспорт V1-A.

Единственный источник правды по GUI — `tools/wallfit-desk.html`; здесь те же
решения проверяются числами: п. 1 — рельс стоит в 1 физическом см от края, зазор
между рельсом и предпросмотром тоже 1 см, и предпросмотр отступает 1 см от
противоположного края (см считается по стеклу центрального монитора, не по
аппаратным 96 dpi); п. 2 — кнопки `фото`, `папка`, `‹ ›` и `WallSlice` уходят из
рельса в дека под предпросмотром, дека центрируется по оси центрального монитора
и не резервирует ширину под пустоту (V1-A); п. 3 — библиотека становится
отдельным режимом с четырьмя готовыми коврами, каждый показан мини-столом с
тремя зелёными рамками и меткой происхождения; п. 4 — полоса по дефолту
выключена; п. 5 — «лист предпросмотра» удалён; п. 6 — «раскладка» переезжает в
меню «⋮», там же, где «о программе».

Живой стол и живой фон не трогаются: раскладка кладётся фикстурой.
"""

import json
import os
import re
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, Path(__file__).resolve().parents[1])

from wallgen_app import deskview, service, slicer, wallfit  # noqa: E402

from tests.test_window_sizing import _walk  # noqa: E402

FIXTURE = Path(__file__).with_name("fixtures") / "probe-three.json"
SHELL = Path(__file__).resolve().parents[2] / "tools" / "wallfit-desk.html"


def html() -> str:
    return SHELL.read_text(encoding="utf-8")


def css_rule(css: str, selector: str) -> str:
    """Тело правила для точно указанного селектора, или пустая строка.

    Селектор вправе стоять в группе (`#deck, #vaultDeck { …}`): правка 29.11 (ночь)
    свела деку нарезки и деку WallVault в общие правила. После селектора разрешён
    список через запятую, но не продолжение составного (`#deck .row` — не он).
    """
    m = re.search(
        rf"(?:^|[\s,{{}}])\s*{re.escape(selector)}(?![\w-])\s*(?:,[^{{}}]*)?\{{([^}}]*)\}}",
        css, re.M)
    return m.group(1) if m else ""


class Desk(unittest.TestCase):
    def setUp(self):
        self.desk = wallfit.parse_desk(json.loads(FIXTURE.read_text(encoding="utf-8")))


class Geometry(Desk):
    """П. 1: сантиметр берётся со стекла центрального монитора."""

    def test_one_physical_centimeter_is_measured_on_the_central_panel(self):
        # DP-2: 1920 px при 598 мм => 3,2107 px/мм => 32,1 px на сантиметр
        self.assertAlmostEqual(deskview.cm_px(self.desk), 32.107, places=2)
        self.assertEqual(round(deskview.cm_px(self.desk)), 32)

    def test_the_central_panel_is_the_one_nearest_the_desk_center(self):
        self.assertEqual(deskview.central_panel(self.desk).name, "DP-2")

    def test_the_rail_track_stays_thirty_four_hundred(self):
        self.assertEqual(deskview.RAIL_W, 340)
        self.assertEqual(deskview.RAIL_PAD, 16)

    def test_the_mockup_lays_out_the_three_centimeter_gutters(self):
        css = html()
        self.assertIn("--cm:", css, "в макете нет токена сантиметра")
        main = css_rule(css, "main")
        self.assertIn("var(--cm)", main, f"main не отступает на сантиметр: {main!r}")
        self.assertIn("340px", main)


class TransportDeck(Desk):
    """П. 2 + V1-A: дека под предпросмотром, по содержимому, центр на оси DP-2."""

    def test_axis_x_is_the_center_of_the_central_panel(self):
        view = deskview.fit_mm(self.desk, 1484, 970)
        panel = deskview.central_panel(self.desk)
        mm = panel.mm_rect[0] + panel.mm_rect[2] / 2
        self.assertAlmostEqual(deskview.deck_axis_x(1484, 970, self.desk),
                               view.x(mm), places=6)

    def test_the_deck_carries_the_buttons_that_left_the_rail(self):
        css = html()
        deck = re.search(r'<div id="deck".*?</div>', css, re.S)
        self.assertIsNotNone(deck, "в макете нет блока #deck")
        body = deck.group(0)
        for control in ("wfPhoto", "wfFolder", "wfPrev", "wfNext", "wfSave"):
            self.assertIn(f'id="{control}"', body, f"{control} не в деке")

    def test_the_rail_no_longer_holds_them(self):
        rail = re.search(r'<aside id="railL">.*?</aside>', html(), re.S).group(0)
        for control in ("wfPhoto", "wfFolder", "wfPrev", "wfNext", "wfSave"):
            self.assertNotIn(f'id="{control}"', rail, f"{control} остался в рельсе")

    def test_the_deck_does_not_reserve_empty_width(self):
        css = html()
        rule = css_rule(css, "#deck")
        self.assertIn("max-content", rule, f"дека резервирует ширину: {rule!r}")
        self.assertIn("translateX(-50%)", rule, "дека не центрируется по оси")

    def test_margins_place_the_deck_center_on_the_axis(self):
        # ось на 18 левее центра стадии: весь сдвиг уходит в правое поле
        self.assertEqual(deskview.deck_margins(1484, 733.0), (0, 18))
        start, end = deskview.deck_margins(1484, 900.0)
        self.assertEqual((start, end), (316, 0))
        self.assertEqual((start + 1484 - end) / 2, 900.0)

    def test_the_mockup_falls_back_to_the_measured_centimetre(self):
        """До первого `probe` окно не может знать см/px — токен макета и есть дефолт."""
        self.assertEqual(deskview.CM_DEFAULT, 32)
        self.assertIn("--cm:32px", html().replace(" ", ""))


class LibraryMode(Desk):
    """П. 3: библиотека — отдельный режим, 4 ковра, метка происхождения."""

    def test_the_mockup_paints_four_finished_walls(self):
        css = html()
        items = re.findall(r'class="libItem"', css)
        self.assertEqual(len(items), 4, f"ковров в макете {len(items)}, нужно 4")

    def test_every_wall_shows_three_green_frames_and_one_badge(self):
        css = html()
        grid = re.search(r'<div id="libGrid".*?\n  </div>', css, re.S)
        self.assertIsNotNone(grid, "в макете нет #libGrid")
        body = grid.group(0)
        self.assertEqual(len(re.findall(r'class="libBadge"', body)), 4)
        self.assertEqual(len(re.findall(r'class="libMon"', body)), 12)

    def test_the_frames_use_the_accent_of_the_desk_panels(self):
        rule = css_rule(html(), ".libMon")
        self.assertIn("var(--ok)", rule, f"рамки ковра не зелёные: {rule!r}")

    def test_the_library_is_a_mode_not_a_popover_list(self):
        modes = re.findall(r'name="mode"[^>]*?value="([a-z]+)"', html())
        self.assertIn("library", modes, f"режимов в списке шапки: {modes}")


class BandDefault(unittest.TestCase):
    """П. 4: полоса по дефолту выключена."""

    def test_band_field_defaults_to_zero(self):
        field = next(f for f in slicer.FIELDS if f.key == "band_mm")
        self.assertEqual(field.default, "0", "полоса по дефолту всё ещё включена")

    def test_empty_field_still_sends_the_default(self):
        """Пустое поле не значит «не отправляем»: иначе движок сам включит 40 мм."""
        self.assertEqual(slicer.options({}).get("band_mm"), "0")

    def test_the_mockup_starts_with_the_band_off(self):
        m = re.search(r"bandOn:\s*(true|false)", html())
        self.assertIsNotNone(m, "в макете нет начального состояния полосы")
        self.assertEqual(m.group(1), "false")


class PreviewSheetGone(unittest.TestCase):
    """П. 5: «лист предпросмотра» удалён вместе с его масштабом."""

    def test_no_preview_fields_remain(self):
        keys = {f.key for f in slicer.FIELDS}
        self.assertNotIn("preview", keys)
        self.assertNotIn("preview_px_per_mm", keys)


class LayoutInMenu(unittest.TestCase):
    """П. 6: «раскладка» — в меню «⋮», там же, где «о программе»."""

    def setUp(self):
        try:
            import gi

            gi.require_version("Gtk", "3.0")
            gi.require_version("Gdk", "3.0")
            from wallgen_app import gui  # noqa: F401
        except Exception:
            self.skipTest("нет PyGObject/Gtk 3.0")
        import inspect

        from wallgen_app import gui

        self.src = inspect.getsource(gui)

    def test_the_menu_holds_layout_next_to_about(self):
        items = re.search(r"for label, handler in \((.*?)\n        \):", self.src, re.S)
        self.assertIsNotNone(items, "не найден список пунктов меню «⋮»")
        labels = re.findall(r'\("([^"]+)"', items.group(1))
        self.assertIn("раскладка…", labels, f"пункты меню: {labels}")
        self.assertGreater(labels.index("раскладка…"), labels.index("о программе") - 2,
                           "«раскладка» уехала далеко от «о программе»")

    def test_the_layout_field_left_the_rail(self):
        self.assertNotIn("monitors", {f.key for f in slicer.FIELDS},
                         "поле раскладки всё ещё в рельсе")


class WindowTest(unittest.TestCase):
    """Те же шесть пунктов в GTK-окне: дека, сантиметр, режим библиотеки, меню.

    Живой фон не трогается, стол читается только через `wallfit probe` (read-only),
    ковры строятся из подставленных `Item` — без записи на диск.
    """

    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        try:
            import gi

            gi.require_version("Gtk", "3.0")
            gi.require_version("Gdk", "3.0")
            from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: F401
        except Exception:
            self.skipTest("нет PyGObject/Gtk 3.0")
        from wallgen_app import gui

        self.Gdk, self.Gio, self.GLib, self.Gtk = Gdk, Gio, GLib, Gtk
        self.gui = gui

    def pump(self, ms):
        # Тот же недобивающий цикл, что и в `test_owner_edits_2911c`: блокирующая
        # итерация съедает бюджет ожиданием события X вместо разложения окна.
        end = self.GLib.get_monotonic_time() + ms * 1000
        while self.GLib.get_monotonic_time() < end:
            if self.Gtk.events_pending():
                self.Gtk.main_iteration_do(False)
            else:
                time.sleep(0.002)

    def wait(self, cond, budget: int = 4000):
        """Ждать условия цикла, а не фиксированной паузы (см. `pump`)."""
        end = self.GLib.get_monotonic_time() + budget * 1000
        while self.GLib.get_monotonic_time() < end:
            if cond():
                return True
            self.pump(50)
        return False

    def fullscreen_state(self, win):
        return int(win.get_window().get_state() & self.Gdk.WindowState.FULLSCREEN)

    def make_window(self):
        WindowTest.seq += 1
        holder = {}
        app = self.Gtk.Application(
            application_id=f"ru.wallgen.test.evening{WindowTest.seq}",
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

    def walk(self, widget):
        return list(_walk(widget, self.Gtk))

    # ------------------------------------------------------------------ дека

    def test_the_deck_sits_under_the_preview(self):
        win = self.make_window()
        kids = win.stage_column.get_children()
        self.assertIn(win.deck, kids)
        self.assertGreater(kids.index(win.deck), kids.index(win.stage),
                           "дека встала над предпросмотром")

    def test_the_rail_no_longer_holds_the_transport(self):
        win = self.make_window()
        rail = self.walk(win.rail)
        deck = self.walk(win.deck)
        for name in ("prev_btn", "next_btn", "folder_count", "slice_run_btn",
                     "pick_photo_btn", "pick_folder_btn"):
            with self.subTest(name=name):
                widget = getattr(win, name)
                self.assertIn(widget, deck, f"{name} не в деке")
                self.assertNotIn(widget, rail, f"{name} остался в рельсе")

    def test_the_deck_button_is_the_accented_action(self):
        win = self.make_window()
        self.assertEqual(win.slice_run_btn.get_label(), "WallSlice")
        self.assertIn("suggested-action",
                      win.slice_run_btn.get_style_context().list_classes())

    def test_the_window_offsets_the_blocks_by_a_centimetre(self):
        """П. 1: и слева, и между, и справа — один физический см, а не 96 dpi."""
        win = self.make_window()
        cm = win.cm_px()
        self.assertEqual(win.root.get_margin_start(), cm)
        self.assertEqual(win.root.get_margin_end(), cm)
        self.assertEqual(win.root.get_spacing(), cm)
        if win.desk is not None:
            self.assertEqual(cm, round(deskview.cm_px(win.desk)))

    def test_the_rail_block_is_centered_by_the_same_padding(self):
        rule = css_rule(self.gui.CSS, ".rail")
        self.assertIn(f"{deskview.RAIL_PAD}px", rule,
                      f"поля рельса не равны RAIL_PAD: {rule!r}")

    # ------------------------------------------------------------ библиотека

    def test_the_library_mode_replaces_the_preview_with_carpets(self):
        """П. 3: режим = сетка ковров на месте предпросмотра, дека остаётся."""
        win = self.make_window()
        win.items = [service.Item(Path(f"/tmp/обои-{i}.png"), "generated", "modern",
                                  "01-copper", i, f"обои-{i}", 0.0, 1024)
                     for i in range(3)]
        win._reload_lib()
        win.set_mode("library")
        self.assertFalse(win.stage.get_visible(), "холостой предпросмотр под сеткой")
        self.assertTrue(win.lib_grid.get_visible())
        self.assertEqual(len(win.carpets), 3)
        self.assertIn(win.deck, win.stage_column.get_children())

    def test_an_empty_library_says_so_instead_of_showing_four_frames(self):
        win = self.make_window()
        win.items = []
        win._reload_lib()
        win.set_mode("library")
        self.assertEqual(win.carpets, [])
        texts = " ".join(w.get_text() for w in self.walk(win.lib_grid)
                         if isinstance(w, self.Gtk.Label))
        self.assertIn("библиотека пуста", texts)

    def test_leaving_the_library_brings_the_preview_back(self):
        win = self.make_window()
        win.set_mode("library")
        win.set_mode("wallfit")
        self.assertTrue(win.stage.get_visible())
        self.assertFalse(win.lib_grid.get_visible())

    def test_the_deck_action_moves_to_the_vault_deck(self):
        """Правка 29.11 (ночь): «поставить» ушло из деки нарезки в деку WallVault.

        Дека нарезки остаётся `WallSlice` при любом режиме, листание и постановка
        живут в своей деке под именем `WallPlace`.
        """
        win = self.make_window()
        win.set_mode("library")
        self.assertEqual(win.slice_run_btn.get_label(), "WallSlice")
        self.assertEqual(win.vault_place_btn.get_label(), "WallPlace")
        self.assertFalse(win.deck.get_visible(), "дека нарезки лезет в WallVault")
        self.assertTrue(win.vault_deck.get_visible())
        win.set_mode("wallfit")
        self.assertTrue(win.deck.get_visible())
        self.assertFalse(win.vault_deck.get_visible())

    def test_a_layout_change_during_a_cut_keeps_the_button_off(self):
        """`_apply_mode` вызывается и на смене складки: он не вправе включать кнопку прогона.

        Потянуть окно за край во время `wallfit fit` — и акцентная кнопка снова живая,
        если доступность вне библиотеки проставлять безусловно. Пара дверей `renderStatus`
        (`btn.disabled = rc !== 0`) видна и здесь: без кадра rc 8, и после прогона
        кнопка остаётся выключенной. Что дверь прогона открывается вместе с кадром —
        `test_verdict_mirror.WindowVerdict.test_the_cut_door_and_the_frame_door`.
        """
        win = self.make_window()
        win.slice_run_btn.set_sensitive(False)
        win._slicing = True
        win._apply_mode()
        self.assertFalse(win.slice_run_btn.get_sensitive(),
                         "раскладка вернула кнопку нарезки посреди прогона")
        win._slicing = False
        win._apply_mode()
        self.assertFalse(win.slice_run_btn.get_sensitive(),
                         "без кадра нечего сохранять — кнопка не вправе включиться")
        self.assertEqual(win.slice_run_btn.get_tooltip_text(), "кадр не загружен")

    def test_the_last_radio_is_the_library(self):
        win = self.make_window()
        labels = [w.get_label() for w in self.walk(win.mode_btn.get_popover())
                  if isinstance(w, self.Gtk.RadioButton)]
        self.assertEqual(len(labels), 3, f"режимов в списке: {labels}")
        # Правка 29.11 (ночь): подписи списка = имена режимов, пояснение «библиотека»
        # ушло — режим библиотеки называется `WallVault`; 12.12 из списка ушёл `wallai`.
        self.assertEqual(labels[-1], "WallVault")

    # ----------------------------------------------------------------- меню

    def test_the_menu_item_carries_the_layout_key_into_the_recipe(self):
        """П. 6: раскладка больше не поле, но обязана доехать до `fit --monitors`."""
        win = self.make_window()
        self.assertNotIn("monitors", win.slice_fields)
        values = win.slice_values()
        self.assertEqual(values[slicer.LAYOUT_KEY], win.layout_path)
        self.assertEqual(slicer.options(values)[slicer.LAYOUT_KEY], win.layout_path)

    def test_the_layout_item_sits_in_the_header_menu(self):
        """П. 6: выбор раскладки — в меню шапки рядом с «о программе», не в рельсе."""
        win = self.make_window()
        labels = [w.get_label() for w in self.walk(win.menu_btn.get_popup())
                  if isinstance(w, self.Gtk.MenuItem) and w.get_label()]
        self.assertIn("раскладка…", labels)
        self.assertLess(labels.index("раскладка…"), labels.index("о программе"))
        texts = " ".join(w.get_text() for w in self.walk(win.rail)
                         if isinstance(w, self.Gtk.Label) and w.get_text()).lower()
        self.assertNotIn("раскладк", texts, "поле раскладки осталось в рельсе")

    def test_the_rail_never_claims_the_slack(self):
        """П. 1: рельс стоит у поля, а не центрируется в свободной остатке окна.

        `GtkBox` делит слабину между детьми, у которых `compute_expand` истинен, а
        он наследуется от содержимого: скролл-панель и ряды полей внутри рельса
        сами по себе `hexpand=True`. Без явного пина рельс считается тянущимся,
        забирает половину слабины и уезжает от края — замер 28.11.2026 на `DP-2`
        дал `x=265` вместо `32` при слабине 933 px и предпросмотр 1018 px вместо
        1484. Пин держится на обеих осях: в свёрнутой раскладке тот же дефект
        сдвигает рельс по вертикали.
        """
        win = self.make_window()
        for axis in (self.Gtk.Orientation.HORIZONTAL, self.Gtk.Orientation.VERTICAL):
            with self.subTest(axis=int(axis)):
                self.assertFalse(
                    self.Gtk.Widget.compute_expand(win.rail, axis),
                    "рельс претендует на слабину окна, поэтому поля в 1 см не держит")

    def test_the_header_is_a_row_of_the_content(self):
        """П. 3 и п. 6 в fullscreen: GTK не рисует CSD-титулбар, шапка — ряд содержимого.

        Замер 28.11.2026: `get_titlebar().get_mapped()` — `True` окном, `False` на
        весь экран и снова `True` после выхода. Пока шапка была титулбаром, в
        fullscreen не было ни кнопки режима со списком, ни меню «⋮» с
        «раскладка…» — правки владельца оказались реализованы и недостижимы.
        Пересадка в рантайме невозможна (`gtk_window_set_titlebar()` на реальзованном
        окне — «called on a realized window»), поэтому шапка лежит в содержимом всегда.
        """
        win = self.make_window()
        self.assertIsNone(win.get_titlebar(), "шапка всё ещё CSD-титулбар")
        self.assertIs(win.header.get_parent(), win.shell)
        self.assertEqual(win.shell.get_children()[0], win.header,
                         "шапка в содержимом, но не первым рядом")
        win.fullscreen()
        # 30.11 утро: в составе полного гейта этот тест пропускался при фиксированном
        # бюджете 700 мс, хотя Muffin пускает окно за 15,3 мс без нагрузки и за 25,5 мс
        # под шестью busy-циклами. Ждём состояние, а не паузу; потолок щедрый.
        if not self.wait(lambda: self.fullscreen_state(win), budget=12000):
            geo = win.get_window().get_geometry()
            self.skipTest(
                "WM не пустил окно в fullscreen за 12 с: "
                f"состояние={self.fullscreen_state(win)} "
                f"окно={geo.width}x{geo.height} mapped={win.get_mapped()}")
        self.assertTrue(win.header.get_mapped(), "в fullscreen шапки не видно")
        self.assertTrue(win.mode_btn.get_mapped(), "в fullscreen нет списка режимов")
        self.assertTrue(win.menu_btn.get_mapped(), "в fullscreen нет меню «⋮»")
        win.unfullscreen()
        self.wait(lambda: not self.fullscreen_state(win), budget=12000)
        self.assertTrue(win.header.get_mapped())

    def test_the_window_starts_with_the_live_layout(self):
        win = self.make_window()
        self.assertEqual(win.layout_path, str(wallfit.monitors_file()))


if __name__ == "__main__":
    unittest.main()
