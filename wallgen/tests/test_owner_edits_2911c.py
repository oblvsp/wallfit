"""Вторая ночная партия владельца 29.11.2026: WallVault чинит «удалить», листает
ковры страницами и забирает рельс.

Четыре решения записаны в макет `tools/wallfit-desk.html` (единственный источник
правды) раньше, чем в GTK: класс `Mockup` сторожит макет и уже зелёный, классы
`Window*` проверяют окно и сейчас красные — `gui.py` про эти решения не знает.

* «удалить» в WallVault не работал. Живой каталог на 29.11 — 9 обоев, все
  `kind="sliced"`, а guard пропускал только `kind="generated"`: кнопка была глухая.
  Теперь удаляется всё видимое в WallVault; для `kind="source"` — исходного фото
  владельца, а не результата движка — одно подтверждение. «Удалить все
  сгенерированные» не тронуто.
* дека WallVault отдельная: «↑ WallPlace ↓» плюс счётчик страниц по 4 ковра. Кнопок
  `фото` и `папка` в ней нет — источники подхватываются сами.
* в WallVault рельс скрыт целиком, превью и дека центрируются по окну, а не по оси
  стола (в макете `main.vault { padding:0 }` и отключённые `deck_margins`).
* подписи режимов в списке = те же четыре имени, что показывает кнопка, — одной
  таблицей вместо `MODE_TITLES` + `MODE_BTN_LABELS`.

Живой стол, живой фон и живой config.json не трогаются: ковры — подставные `Item` в
`tmpdir`, а постановка на фон перехватывается до `service.apply_path`.
"""

import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, Path(__file__).resolve().parents[1])

from wallgen_app import deskview, gui, service  # noqa: E402

from tests.test_owner_edits_2811b import css_rule, html  # noqa: E402
from tests.test_window_sizing import _walk  # noqa: E402

MODE_LABELS = {"wallfit": "WallFit", "wallgen": "WallGen",
               "wallai": "WallAI", "library": "WallVault"}


def js_body(src: str, start: str) -> str:
    """Тело функции макета от `start` до закрывающей строки `}`."""
    tail = src[src.index(start):]
    return tail[: tail.index("\n}\n")]


def py_method(src: str, name: str) -> str:
    """Тело метода `gui.py` от объявления до следующего метода того же уровня."""
    m = re.search(rf"^    def {re.escape(name)}\(.*?(?=^    def |\Z)", src, re.S | re.M)
    return m.group(0) if m else ""


class Mockup(unittest.TestCase):
    """Сторож единственного источника правды — то, что макет получил раньше кода."""

    def test_the_vault_deck_holds_only_the_pager(self):
        src = html()
        block = re.search(r'<div id="vaultDeck".*?\n    </div>', src, re.S)
        self.assertIsNotNone(block, "в макете нет #vaultDeck")
        markup = block.group(0)
        ids = re.findall(r'<button[^>]*id="(\w+)"', markup)
        self.assertEqual(ids, ["libPrev", "libSave", "libNext"], f"состав деки: {ids}")
        self.assertIn(">WallPlace<", markup, "акцент WallVault назван не WallPlace")

    def test_the_vault_hides_the_rail_and_centers_by_the_window(self):
        src = html()
        self.assertIn("display:none", css_rule(src, "main.vault #railL"),
                      "в WallVault рельс не скрыт")
        self.assertIn("padding:0", css_rule(src, "main.vault"), "WallVault не снял поля")
        rule = css_rule(src, "main.vault #deck, main.vault #vaultDeck")
        self.assertIn("align-self:center", rule, "дека WallVault не центрируется по окну")
        body = js_body(src, "function applyMode()")
        self.assertIn('classList.toggle("vault", lib)', body, "`applyMode` не включает vault")
        self.assertIn('document.getElementById("vaultDeck").hidden = !lib', body,
                      "`applyMode` не показывает деку WallVault")

    def test_the_vault_pages_four_carpets(self):
        src = html()
        self.assertIn("S.libPage * 4, S.libPage * 4 + 4",
                      js_body(src, "function paintLibGrid()"), "сетка не листается")
        self.assertIn("страница", js_body(src, "function syncVault(total)"),
                      "счётчик WallVault не говорит номер страницы")

    def test_the_mode_names_are_one_table(self):
        src = html()
        table = js_body(src, "const MODE_BTN")
        for name, label in MODE_LABELS.items():
            with self.subTest(mode=name):
                self.assertTrue(re.search(rf'{name}:\s*"{label}"', table),
                                f"в макете нет пары {name} → {label}")
        flat = re.sub(r"\n\s+", " ", src)
        radios = re.findall(r'<input type="radio" name="mode" value="(\w+)"[^>]*>(\w+)<',
                            flat)
        self.assertEqual(dict(radios), MODE_LABELS, "подписи радио разошлись с кнопкой")

    def test_delete_is_gated_by_the_selection_only(self):
        self.assertIn('document.getElementById("libDel").disabled = !sel;', html(),
                      "в макете «удалить» по-прежнему зависит от происхождения файла")


class ModeNames(unittest.TestCase):
    """Окно: одна таблица подписей вместо двух (правка 29.11, п. 4)."""

    def test_there_is_exactly_one_mode_table(self):
        self.assertEqual(gui.MODE_LABELS, MODE_LABELS)
        for old in ("MODE_TITLES", "MODE_BTN_LABELS"):
            self.assertFalse(hasattr(gui, old), f"`{old}` осталась — таблицы снова две")


class WindowCase(unittest.TestCase):
    """Общий подъём окна: песочница обоев в tmpdir, живой фон не трогается."""

    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        try:
            import gi

            gi.require_version("Gtk", "3.0")
            from gi.repository import Gio, GLib, Gtk
        except Exception:
            self.skipTest("нет PyGObject/Gtk 3.0")

        self.GLib, self.Gtk = GLib, Gtk
        type(self).seq += 1
        holder = {}
        app = Gtk.Application(
            application_id=f"ru.wallgen.test.{self.__class__.__name__.lower()}{WindowCase.seq}",
            flags=Gio.ApplicationFlags.NON_UNIQUE)

        def on_activate(active_app):
            win = gui.MainWindow(active_app)
            win.show_all()
            holder["win"] = win
            active_app.quit()

        app.connect("activate", on_activate)
        app.run([])
        self.win = holder["win"]
        # Тест владеет `items`: фоновое перечитывание (тик раз в 30 с и фокус окна)
        # приносит живую библиотеку прямо во время проверки — замер 29.11 дал 4
        # реальных обоя вместо девяти подставных. Явные перечитки остаются.
        self.win._refresh_visible = lambda: None
        self.addCleanup(self.win.destroy)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pump(1200)

    def pump(self, ms):
        """Прокрутить главный цикл, не засыпая на ожидании события X.

        `main_iteration_do(True)` спит в poll(): замер 29.11 — 8 итераций за 900 мс
        против 180 у этого цикла. Разложение окна после маппинга и отложенный
        `search-changed` приходят из dispatch'ей цикла, поэтому под нагрузкой
        полного гейта фиксированный бюджет истекал раньше них.
        """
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

    def wait_layout(self, *widgets, budget: int = 4000):
        """Дождаться реального разложения виджетов."""
        return self.wait(lambda: all(w.get_allocated_width() > 1
                                     and w.get_allocated_height() > 1
                                     for w in widgets), budget)

    def layout_state(self, *widgets):
        """Почему «не разложено» — числа падения читались из лога, без пересъёмки."""
        bits = [f"{type(w).__name__} {w.get_allocation().width}x"
                f"{w.get_allocation().height} mapped={w.get_mapped()} "
                f"visible={w.get_visible()}" for w in widgets]
        win = self.win.get_allocation()
        bits.append(f"окно {win.width}x{win.height} mapped={self.win.get_mapped()}")
        return " · ".join(bits)

    def walls(self, n, kind="sliced", tag="обои"):
        out = []
        for i in range(n):
            path = Path(self.tmp.name) / f"{tag}-{i}.png"
            path.write_bytes(b"\x89PNG\r\n\x1a\n")
            out.append(service.Item(path, kind, "wall", "01-copper", i,
                                    f"{tag}-{i}", 0.0, 1024))
        return out

    def in_library(self, n=9):
        self.win.items = self.walls(n)
        self.win._reload_lib()
        self.win.set_mode("library")
        # Разложение деки и сетки даёт Muffin, а не мы: в прогоне гейта 29.11 окно
        # стояло 1×1 дольше 900 мс, поэтому здесь условие с потолком, а не пауза.
        # Потолок щедрый, потому что здоровый прогон выходит на первом же витке, а
        # ждём по очереди: падение должно называть виджет, а не «что-то из двух».
        deck = self.wait_layout(self.win.vault_deck, budget=12000)
        grid = self.wait_layout(self.win.lib_grid, budget=12000)
        self.assertTrue(
            deck and grid,
            f"WallVault не разложил деку={deck} сетку={grid}: "
            + self.layout_state(self.win.vault_deck, self.win.lib_grid))
        self.pump(300)


class WindowChrome(WindowCase):
    """Рельс, центрирование и деки режима WallVault."""

    def test_the_radio_label_and_the_button_agree_per_mode(self):
        for name in gui.MODE_NAMES:
            with self.subTest(mode=name):
                self.win.set_mode(name)
                self.pump(200)
                self.assertEqual(self.win.mode_radios[name].get_label(), MODE_LABELS[name])
                self.assertEqual(self.win.mode_btn.get_label(), MODE_LABELS[name])

    def test_the_rail_is_hidden_only_in_the_vault(self):
        self.assertTrue(self.win.rail.get_mapped(), "рельс пропал вне WallVault")
        self.in_library()
        self.assertFalse(self.win.rail.get_visible(), "в WallVault рельс виден")
        self.assertFalse(self.win.rail.get_mapped(), "в WallVault рельс резервирует ширину")
        self.win.set_mode("wallfit")
        self.pump(600)
        self.assertTrue(self.win.rail.get_mapped(), "рельс не вернулся из WallVault")

    def test_the_vault_blocks_center_on_the_window(self):
        self.in_library()
        center = self.win.get_allocation().width / 2
        self.assertEqual(
            (self.win.root.get_spacing(), self.win.root.get_margin_start(),
             self.win.root.get_margin_end()), (0, 0, 0),
            "WallVault оставил поля и зазор между колонками")
        for widget in (self.win.vault_deck, self.win.lib_grid):
            with self.subTest(widget=type(widget).__name__):
                alloc = widget.get_allocation()
                self.assertGreater(alloc.width, 1, "виджет не разложен")
                self.assertLess(abs(alloc.x + alloc.width / 2 - center), 1.0,
                                f"центр {alloc.x + alloc.width / 2:g} вне окна ({center:g})")

    def test_the_gutters_and_the_deck_axis_return_with_the_rail(self):
        self.in_library()
        self.win.set_mode("wallfit")
        self.pump(600)
        cm = self.win.cm_px()
        self.assertEqual(self.win.root.get_spacing(), cm)
        self.assertEqual(self.win.root.get_margin_start(), cm)
        if self.win.desk is not None:
            stage_w, stage_h = self.win._stage_box()
            axis = deskview.deck_axis_x(stage_w, stage_h, self.win.desk)
            self.assertEqual((self.win.deck.get_margin_start(),
                              self.win.deck.get_margin_end()),
                             deskview.deck_margins(stage_w, axis),
                             "ось стола не вернулась после WallVault")

    def test_the_vault_gets_its_own_deck_without_the_source_buttons(self):
        self.in_library()
        self.assertTrue(self.win.vault_deck.get_mapped(), "деки WallVault нет")
        self.assertFalse(self.win.deck.get_mapped(), "дека нарезки лезет в WallVault")
        buttons = [w for w in self.descendants(self.win.vault_deck)
                   if isinstance(w, self.Gtk.Button)]
        self.assertEqual(len(buttons), 3, f"в деке WallVault {len(buttons)} кнопок")
        self.assertEqual(self.win.vault_place_btn.get_label(), "WallPlace")
        for name in ("pick_photo_btn", "pick_folder_btn"):
            self.assertNotIn(getattr(self.win, name), buttons,
                             f"{name} переехала в деку WallVault")

    def test_the_slice_deck_never_renames_its_accent(self):
        self.win.set_mode("wallfit")
        self.pump(200)
        self.assertEqual(self.win.slice_run_btn.get_label(), "WallSlice")
        self.in_library()
        self.win.set_mode("wallgen")
        self.pump(200)
        self.assertEqual(self.win.slice_run_btn.get_label(), "WallSlice",
                         "акцент деки снова переименовывается под режим")

    def test_wallplace_places_the_selected_carpet(self):
        placed = []
        self.win._apply_selected = lambda *_: placed.append(True)
        self.win.items = self.walls(1)
        self.win._reload_lib()
        self.win.set_mode("library")
        self.pump(600)
        self.assertFalse(self.win.vault_place_btn.get_sensitive(),
                         "WallPlace активна без выбранного ковра")
        self.win.select_item(self.win.items[0])
        self.pump(400)
        self.assertTrue(self.win.vault_place_btn.get_sensitive())
        self.win.vault_place_btn.clicked()
        self.assertEqual(placed, [True], "WallPlace не поставила ковёр")

    def descendants(self, widget):
        return list(_walk(widget, self.Gtk))


class WindowPaging(WindowCase):
    """Страницы по четыре: счётчик, границы, фильтр."""

    def test_the_vault_pages_four_carpets_at_a_time(self):
        self.in_library(9)
        self.assertEqual([i.title for i in self.win.carpets],
                         [f"обои-{i}" for i in range(4)])
        self.assertEqual(self.win.vault_count.get_text(),
                         "ковры 1–4 из 9 · страница 1 из 3")
        self.assertFalse(self.win.vault_prev_btn.get_sensitive(),
                         "«вверх» активна на первой странице")
        self.assertTrue(self.win.vault_next_btn.get_sensitive())
        self.win._vault_page(1)
        self.pump(600)
        self.assertEqual([i.title for i in self.win.carpets],
                         [f"обои-{i}" for i in range(4, 8)])
        self.assertEqual(self.win.vault_count.get_text(),
                         "ковры 5–8 из 9 · страница 2 из 3")
        self.win._vault_page(1)
        self.pump(600)
        self.assertEqual([i.title for i in self.win.carpets], ["обои-8"])
        self.assertEqual(self.win.vault_count.get_text(),
                         "ковры 9–9 из 9 · страница 3 из 3")
        self.assertFalse(self.win.vault_next_btn.get_sensitive(),
                         "«вниз» активна на последней странице")
        self.win._vault_page(1)
        self.pump(600)
        self.assertEqual([i.title for i in self.win.carpets], ["обои-8"],
                         "листание ушло за конец списка")

    def test_an_empty_vault_says_so(self):
        self.in_library(0)
        self.assertEqual(self.win.vault_count.get_text(), "ковров не найдено")
        self.assertFalse(self.win.vault_prev_btn.get_sensitive())
        self.assertFalse(self.win.vault_next_btn.get_sensitive())

    def test_a_shrunk_list_clamps_the_page(self):
        self.in_library(9)
        self.win._vault_page(1)
        self.win._vault_page(1)
        self.pump(400)
        self.assertEqual(self.win.lib_page, 2)
        self.win.items = self.walls(3)
        self.win._reload_lib()
        self.pump(600)
        self.assertEqual(self.win.lib_page, 0, "страница осталась за границей списка")
        self.assertEqual([i.title for i in self.win.carpets],
                         ["обои-0", "обои-1", "обои-2"])

    def test_the_page_follows_the_filter(self):
        self.in_library(9)
        self.win.filter_entry.set_text("обои-8")
        # В WallVault рельс скрыт, а `Gtk.SearchEntry` отдаёт `search-changed`
        # только на следующем витке цикла: замер 29.11 — 157 мс. Макету (`oninput=
        # "renderLib()"`) это не противоречит: обработчик тот же, разится циклом.
        self.assertTrue(
            self.wait(lambda: [i.title for i in self.win.carpets] == ["обои-8"]),
            "фильтр не дошёл до сетки ковров")
        self.assertEqual(self.win.vault_count.get_text(),
                         "ковры 1–1 из 1 · страница 1 из 1")


class WindowDelete(WindowCase):
    """Окно: «удалить» работает по всему видимому списку (правка 29.11, п. 1)."""

    def pick(self, kind):
        item = self.walls(1, kind=kind, tag=kind)[0]
        self.win.items = [item]
        self.win._reload_lib()
        self.win.select_item(item)
        self.pump(300)
        return item

    def test_any_visible_wall_can_be_deleted(self):
        for kind in ("sliced", "generated", "classic", "source"):
            with self.subTest(kind=kind):
                item = self.pick(kind)
                self.assertTrue(self.win.btn_delete.get_sensitive(),
                                f"«удалить» глухая к kind={kind}")
                asked = []
                # окно общее между subTest'ами: подтверждение подменяем на каждом шаге
                self.win._confirm_delete = lambda wall: asked.append(wall.kind) or True
                self.win._delete_selected()
                self.assertFalse(item.path.exists(), f"kind={kind} не удалился")
                self.assertEqual(asked, ["source"] if kind == "source" else [],
                                 f"подтверждение для kind={kind} не там, где надо")

    def test_an_original_is_deleted_after_one_confirm(self):
        item = self.pick("source")
        asked = []

        def refuse(wall):
            asked.append(wall.kind)
            return False

        self.win._confirm_delete = refuse
        self.win._delete_selected()
        self.assertEqual(asked, ["source"], "исходник удалили без подтверждения")
        self.assertTrue(item.path.exists(), "отказ подтверждённого диалога удалил файл")
        self.win._confirm_delete = lambda wall: True
        self.win._delete_selected()
        self.assertFalse(item.path.exists(), "подтверждённое удаление не сработало")

    def test_the_confirm_dialog_names_the_file(self):
        """Подтверждение — собственный метод: тест не открывает модальный диалог."""
        src = Path(gui.__file__).read_text(encoding="utf-8")
        body = py_method(src, "_confirm_delete")
        self.assertTrue(body, "в `gui.py` нет `_confirm_delete`")
        self.assertIn("path.name", body, "диалог не называет, какой файл уходит")
        self.assertIn("Gtk.MessageDialog", body, "подтверждение не диалог")

    def test_delete_all_still_only_touches_generated(self):
        """«Удалить все сгенерированные» — прежнее: срезам и исходникам там не место."""
        src = Path(gui.__file__).read_text(encoding="utf-8")
        body = py_method(src, "_delete_all")
        self.assertIn('kind == "generated"', body, "массовое удаление вышло за generated")
        self.assertIn("service.delete_generated", body)
        self.assertNotIn("unlink", body, "массовое удаление обходит сервис")


if __name__ == "__main__":
    unittest.main()
