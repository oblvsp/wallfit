"""Ночные правки владельца 29.11.2026: шапка без дублей, имя WallStudio, имена режимов.

Четыре решения, принятые по двум скриншотам окна:

* подзаголовок «стол измерен линейкой · нарезка и генерация в левом рельсе» убирается
  совсем — он был и в `hb.props.subtitle`, и в `#tbNote` макета;
* п. A — дубль шапки. Шапка лежит в содержимом (в fullscreen GTK3 титулбар не рисует),
  а Muffin в оконном режиме добавляет свой титлбар с теми же именем и кнопками
  (`_NET_FRAME_EXTENTS 0,0,32,0`): на скриншоте 29.11 видно и «WallGen» дважды, и две
  пары `– ▢ ✕`. В оконном режиме наша строка не показывает ни заголовок, ни кнопки
  окна, в fullscreen — возвращает и то, и другое;
* имя программы — **WallStudio**. Только отображаемое: идентификаторы
  (`application_id`, `APP = "wallgen-app"`, пакет `wallgen_app`, шимы `wallgenctl` /
  `wallgen-gui`, `Icon=`, `StartupWMClass`) не меняются — это поведение и живой каталог
  конфига, а не вывеска;
* кнопка режима показывает текущий режим (`WallFit` / `WallGen` / `WallAI` /
  `WallVault`), а акцентная кнопка деки называется `WallSlice` — иначе в wallfit в одном
  окне два «WallFit».

Живой стол и живой фон не трогаются: окно поднимается с песочницей конфига, раскладка —
фикстурой или read-only `probe`.
"""

import os
import re
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, Path(__file__).resolve().parents[1])

from wallgen_app import gui  # noqa: E402

from tests.test_owner_edits_2811b import html  # noqa: E402

CATCHPHRASE = "стол измерен линейкой"
MODE_LABELS = {"wallfit": "WallFit", "wallgen": "WallGen",
               "wallai": "WallAI", "library": "WallVault"}
SOURCES = Path(gui.__file__).resolve()


def body(src: str, start: str) -> str:
    """Тело функции макета от `start` до закрывающей строки `}`."""
    tail = src[src.index(start):]
    return tail[: tail.index("\n}\n")]


class Catchphrase(unittest.TestCase):
    """Подзаголовок исчезает из обоих источников, а не переезжает в статус-бар."""

    def test_the_catchphrase_is_gone_from_the_mockup(self):
        self.assertFalse(CATCHPHRASE in html(), "фраза осталась в макете")

    def test_the_catchphrase_is_gone_from_the_window(self):
        self.assertFalse(CATCHPHRASE in SOURCES.read_text(encoding="utf-8"),
                         "фраза осталась в `gui.py`")

    def test_the_topbar_holds_only_the_mode_button(self):
        """После фразы над кадром остаётся один интерактив — кнопка режима."""
        top = re.search(r'<header id="topbar">(.*?)<div id="studioPop"', html(), re.S)
        self.assertIsNotNone(top, "в макете нет #topbar с поповером #studioPop")
        ids = re.findall(r'<button[^>]*id="(\w+)"', top.group(1))
        self.assertEqual(ids, ["studioBtn"], f"до поповера в топбаре не одна кнопка: {ids}")


class MockupNames(unittest.TestCase):
    """Те же решения в единственном источнике правды — `tools/wallfit-desk.html`."""

    def test_the_mode_button_table_names_every_mode(self):
        src = html()
        for name, label in MODE_LABELS.items():
            with self.subTest(mode=name):
                self.assertTrue(re.search(rf'{name}:\s*"{label}"', src),
                                f"в макете нет пары {name} → {label}")

    def test_applyMode_renames_the_mode_button(self):
        line = [l for l in body(html(), "function applyMode()").splitlines()
                if "studioBtn" in l and "textContent" in l]
        self.assertTrue(line, "`applyMode` не меняет подпись кнопки режима")

    def test_the_deck_button_is_wallslice_and_the_vault_has_wallplace(self):
        """Акцент деки нарезки не зависит от режима (правка 29.11, ночь).

        Прежняя пара «WallSlice / Поставить» на одной кнопке умерла: в WallVault
        появилась своя дека с `WallPlace`, а `#wfSave` осталась только резать.
        """
        src = html()
        markup = '<button id="wfSave" onclick="deckAction()" disabled>WallSlice</button>'
        self.assertTrue(markup in src, "в разметке деки акцент не WallSlice")
        self.assertIn(">WallPlace<", src, "в деке WallVault нет WallPlace")
        mode = body(src, "function applyMode()")
        self.assertNotIn("wfSave", mode, "`applyMode` снова трогает акцент деки")
        self.assertIn('deck.style.display = S.mode === "wallfit" ? "" : "none"', mode,
                      "дека нарезки не прячется в WallVault")


class DisplayNames(unittest.TestCase):
    """Уровень 1: вывеска меняется, идентификаторы остаются."""

    def test_the_app_name_constant_is_wallstudio(self):
        self.assertEqual(gui.APP_NAME, "WallStudio")

    def test_the_identifiers_are_untouched(self):
        src = SOURCES.read_text(encoding="utf-8")
        self.assertIn("io.github.vsp.wallgen", src, "app id поменяли — это не вывеска")
        self.assertEqual(gui.__name__, "wallgen_app.gui")

    def test_the_settings_dialog_and_about_carry_the_name(self):
        src = SOURCES.read_text(encoding="utf-8")
        self.assertTrue(re.search(r'set_program_name\((?:APP_NAME|"WallStudio")\)', src),
                        "About по-прежнему показывает прежнее имя")
        self.assertTrue(re.search(r'Настройки \{?APP_NAME|"Настройки WallStudio"', src),
                        "диалог настроек назван прежней программой")


class WindowChrome(unittest.TestCase):
    """Окно: заголовок, кнопки и подписи — числами с живых виджетов."""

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
        WindowChrome.seq += 1
        holder = {}
        app = Gtk.Application(
            application_id=f"ru.wallgen.test.chrome{WindowChrome.seq}",
            flags=Gio.ApplicationFlags.NON_UNIQUE)

        def on_activate(active_app):
            win = gui.MainWindow(active_app)
            win.show_all()
            holder["win"] = win
            active_app.quit()

        app.connect("activate", on_activate)
        app.run([])
        self.win = holder["win"]
        self.addCleanup(self.win.destroy)
        self.pump(1200)

    def pump(self, ms):
        # Тот же недобивающий цикл, что и в `test_owner_edits_2911c`: блокирующая
        # итерация съедает бюджет ожиданием события X вместо разложения окна.
        end = self.GLib.get_monotonic_time() + ms * 1000
        while self.GLib.get_monotonic_time() < end:
            if self.Gtk.events_pending():
                self.Gtk.main_iteration_do(False)
            else:
                time.sleep(0.002)

    def test_the_window_title_is_wallstudio(self):
        self.assertEqual(self.win.get_title(), "WallStudio")

    def test_the_windowed_header_repeats_nothing_the_wm_draws(self):
        """Оконный режим: титлбар Muffin уже несёт имя и кнопки — наша строка молчит."""
        hb = self.win.header
        self.assertFalse(hb.get_show_close_button(),
                         "в оконном режиме наша шапка рисует вторые `– ▢ ✕`")
        self.assertEqual(hb.props.title, "",
                         "в оконном режиме наша шапка печатает второй заголовок")

    def test_the_fullscreen_header_brings_both_back(self):
        hb = self.win.header
        self.win._fullscreen = True
        self.win._sync_header()
        # Без `pump`: `_sync_header` синхронный, а за 200 мс цикла из Muffin успевал
        # прийти `window-state-event` реального окна (него fullscreen нет) и сбросить
        # флаг обратно — падение гейта 29.11 в 15:3x. Живой путь флага проверяется
        # отдельным `test_the_fullscreen_flag_is_read_from_the_real_window_state`.
        self.assertTrue(hb.get_show_close_button(), "в fullscreen не осталось кнопок окна")
        self.assertEqual(hb.props.title, "WallStudio")

    def test_the_fullscreen_flag_is_read_from_the_real_window_state(self):
        from gi.repository import Gdk

        self.win.fullscreen()
        self.pump(800)
        if not self.win.get_window().get_state() & Gdk.WindowState.FULLSCREEN:
            self.skipTest("в этой сессии Muffin не применяет fullscreen "
                          "(замер 28.11: флаг стоит при аллокации 900×700)")
        self.assertTrue(self.win._fullscreen, "обработчик window-state-event не поймал флаг")

    def test_the_mode_button_reads_the_current_mode(self):
        for mode, label in MODE_LABELS.items():
            with self.subTest(mode=mode):
                self.win.set_mode(mode)
                self.pump(300)
                self.assertEqual(self.win.mode_btn.get_label(), label)

    def test_the_deck_button_is_wallslice_in_every_mode(self):
        """Правка 29.11 (ночь): акцент деки нарезки больше не притворяется «поставить»."""
        for mode in gui.MODE_NAMES:
            with self.subTest(mode=mode):
                self.win.set_mode(mode)
                self.pump(300)
                self.assertEqual(self.win.slice_run_btn.get_label(), "WallSlice")


if __name__ == "__main__":
    unittest.main()
