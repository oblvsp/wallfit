"""Три вечерних правки владельца 28.11.2026 (вторая партия) — дека и библиотека.

П. 1 — дека стоит рядом кнопок на оси центрального монитора: счётчик
`55/113 · WallPapers` больше не widening-элемент панели, он второй ряд. По замеру
21:26 ряд кнопок занял 221..605 (центр 413), а панель целиком — 221..738 (центр
479.5), то есть кнопки ушли от оси на 66 px.
П. 2 — деки нет в режиме «генерация» (`wallgen`): транспорт относится к кадру,
а не к палитре (режим `wallai` снят 12.12).
П. 3 — библиотека берёт готовые обои не только из четырёх известных подпапок:
обход `wall_dir` рекурсивно плюс папки из истории показов (`state.json`), дедуп по
`realpath`, отбор по размеру холста для всего, что пишет не движок.

Живой стол и живой фон не трогаются: раскладка кладётся фикстурой или read-only
`probe`, обои — только во временной папке.
"""

import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, Path(__file__).resolve().parents[1])

from PIL import Image  # noqa: E402

from wallgen_app import service, settings  # noqa: E402
from wallgen_app.settings import Config  # noqa: E402

from tests.test_owner_edits_2811b import Desk, css_rule, html  # noqa: E402
from tests.test_slicer import EnvCase  # noqa: E402

DECK_PAD = 22  # padding 8px 10px + border 1px: панель шире ряда ровно на поля
MODES = ("wallfit", "wallgen", "library")
CANVAS = (4024, 1920)


def desk_or_skip(case, win):
    """Стол измерен — отдать; движка или снимка раскладки нет — пропуск с причиной.

    `_current_desk()` отказ глотает и пишет причину в ряд статуса: на машине без
    `live-layout.json` тест обязан пропускается, а не падать (рецензия 8, §11 п. 4) —
    тот же класс хрупкости, что снят в fullscreen-тесте ожиданием состояния.
    """
    desk = win._current_desk()
    if desk is None:
        reason = win.status_label.get_text()
        case.skipTest(reason or "стол не измерен, причины в ряду нет")
    return desk


class MockupDeck(Desk):
    """П. 1 и п. 2 в источнике правды — макете."""

    def apply_mode(self) -> str:
        src = html()
        body = src[src.index("function applyMode()"):]
        return body[: body.index("\n}\n")]

    def test_the_deck_is_a_column_and_the_counter_is_its_second_row(self):
        rule = css_rule(html(), "#deck").replace(" ", "")
        self.assertIn("flex-direction:column", rule,
                      f"дека не колонка, счётчик widening-элемент: {rule!r}")

    def test_the_buttons_live_in_one_row_of_the_deck(self):
        body = re.search(r'<div id="deck">(.*?)\n    </div>', html(), re.S)
        self.assertIsNotNone(body, "в макете нет блока #deck")
        row = re.search(r'<div class="row">(.*?)</div>', body.group(1), re.S)
        self.assertIsNotNone(row, "в деке нет ряда .row с кнопками")
        for control in ("wfPhoto", "wfFolder", "wfPrev", "wfNext", "wfSave"):
            self.assertIn(f'id="{control}"', row.group(1), f"{control} не в ряду кнопок")
        self.assertNotIn("deckCount", row.group(1), "счётчик остался в ряду кнопок")
        self.assertIn('id="deckCount"', body.group(1), "счётчика нет вторым рядом деки")

    def test_the_mockup_hides_the_deck_in_generation_and_ai(self):
        """Дека нарезки — только про кадр (правка 29.11, ночь): сверка по условию.

        Прежнее правило перечисляло режимы; теперь их отсекает одно «wallfit», а
        листание живёт в своей деке `#vaultDeck`.
        """
        body = self.apply_mode()
        line = [l for l in body.splitlines() if "deck" in l and "display" in l]
        self.assertTrue(line, "`applyMode` не прячет деку")
        self.assertIn('S.mode === "wallfit"', line[0],
                      f"дека показывается не только в wallfit: {line[0]!r}")
        self.assertIn('document.getElementById("vaultDeck").hidden = !lib', body,
                      "дека WallVault не показывается своим режимом")


class WindowDeck(unittest.TestCase):
    """Те же два пункта в GTK-окне, числами с живыми аллокациями."""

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
        from wallgen_app import gui

        self.GLib, self.Gtk, self.gui = GLib, Gtk, gui
        WindowDeck.seq += 1
        holder = {}
        app = Gtk.Application(
            application_id=f"ru.wallgen.test.deck{WindowDeck.seq}",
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
        self.pump(1500)

    def pump(self, ms):
        # Тот же недобивающий цикл, что и в `test_owner_edits_2911c`: блокирующая
        # итерация съедает бюджет ожиданием события X вместо разложения окна.
        end = self.GLib.get_monotonic_time() + ms * 1000
        while self.GLib.get_monotonic_time() < end:
            if self.Gtk.events_pending():
                self.Gtk.main_iteration_do(False)
            else:
                time.sleep(0.002)

    def test_the_counter_is_a_second_row(self):
        deck = self.win.deck
        row, count = deck.get_children()[:2]
        self.assertEqual(deck.get_orientation(), self.Gtk.Orientation.VERTICAL)
        self.assertEqual(row.get_orientation(), self.Gtk.Orientation.HORIZONTAL)
        self.assertIsInstance(count, self.Gtk.Label)
        buttons = [c for c in row.get_children() if isinstance(c, self.Gtk.Button)]
        self.assertEqual(len(buttons), 5, f"кнопок в ряду {len(buttons)}, нужно 5")

    def test_the_button_row_centers_on_the_axis(self):
        """П. 1: панель по ширине = ряду, иначе центр ряда уезжает от оси."""
        self.win.set_mode("wallfit")
        self.pump(400)
        row = self.win.deck.get_children()[0]
        d, r = self.win.deck.get_allocation(), row.get_allocation()
        self.assertLessEqual(d.width - r.width, DECK_PAD,
                             f"ряд {r.width} px в панели {d.width} px: счётчик всё ещё "
                             "расширяет деку, ряд стоит левее оси на "
                             f"{(d.width - r.width) // 2} px")
        self.assertLessEqual(abs((r.x + r.width / 2) - (d.x + d.width / 2)), 1,
                             "центр ряда не совпадает с центром панели")

    def test_the_deck_is_gone_in_generation(self):
        # правка 29.11 (ночь): в WallVault своя дека листания, кадровая гаснет и там
        expected = {"wallfit": True, "wallgen": False, "library": False}
        for mode in MODES:
            with self.subTest(mode=mode):
                self.win.set_mode(mode)
                self.pump(400)
                self.assertEqual(self.win.deck.get_mapped(), expected[mode])

    def test_the_status_row_survives_a_missing_layout(self):
        """Строка статуса не измеряет стол (рецензия 8, §9 п. 3 — всплывшее).

        Без снятой раскладки `refresh_status()` звал `service.status()` → `probe()` и
        ронял необработанное `WallfitGeometry` на каждом focus-in (трейсбек в логе
        запуска ревьюера). Счётчик срезов от стола не зависит: тот же `library(cfg)`.
        """
        from wallgen_app import wallfit

        live = wallfit.monitors_file()
        if not live.is_file():
            self.skipTest(f"нет живого снимка раскладки {live} — столе нет")
        desk = wallfit.probe(live)
        missing = str(Path("/tmp") / "wallgen-нет-раскладки" / "live-layout.json")
        with unittest.mock.patch.dict(os.environ, {"WALLFIT_MONITORS": missing}):
            self.win.desk = desk                 # стол известен, файла раскладки нет
            try:
                self.win.refresh_status()
            except Exception as exc:
                self.fail(f"строка статуса упала без раскладки: {exc!r}")
            row = self.win.status_label.get_text()
        self.assertIn("срез:", row, f"ряда нет: {row!r}")
        self.assertEqual(
            f"срез: {sum(1 for i in service.library(self.win.cfg) if i.mode == 'sliced')}",
            [part for part in row.split(" · ") if part.startswith("срез:")][0],
            f"число срезов не из библиотеки: {row!r}")

    def test_the_refusal_reason_reaches_the_row_without_crashing(self):
        """Ни стола, ни раскладки: отказ печатается в ряд, исключения наружу нет."""
        missing = str(Path("/tmp") / "wallgen-нет-раскладки" / "live-layout.json")
        with unittest.mock.patch.dict(os.environ, {"WALLFIT_MONITORS": missing}):
            self.win.desk = None
            self.win.layout_path = missing      # ряд строится на этом пути, не на env
            try:
                self.win.refresh_status()
            except Exception as exc:
                self.fail(f"отказ вышел наружу из обработчика: {exc!r}")
            row = self.win.status_label.get_text()
        self.assertIn("нет файла раскладки", row, f"причина не измерена: {row!r}")

    def test_the_cached_refusal_survives_next_refresh(self):
        """Повторный refresh_status (тик таймера, focus-in) не стирает отказ причиной режима."""
        missing = str(Path("/tmp") / "wallgen-нет-раскладки" / "live-layout.json")
        with unittest.mock.patch.dict(os.environ, {"WALLFIT_MONITORS": missing}):
            self.win.desk = None
            self.win.desk_failed = False
            self.win.layout_path = missing
            self.win.refresh_status()
            self.win.set_mode("wallfit")
            self.win.refresh_status()
            row = self.win.status_label.get_text()
        self.assertIn("стол не измерен", row, f"отказ затёрт сводкой: {row!r}")
        self.assertIn("live-layout.json", row, f"потеряно имя файла раскладки: {row!r}")

    def test_the_deck_lands_on_the_axis_when_the_desk_arrives_late(self):
        """Стол пришёл после первой аллокации — поля деки обязаны пересчитаться.

        `_current_desk()` measured лениво: до первого «ok» поля деки считаются по
        полосе без стола, и если после прихода стола их не пересчитать, ряд остаётся
        на центре полосы (+3,7 px от оси 476,3 на тестовом окне 960). Проверяется
        само решение о полях, а не аллокация: она приходит со следующим проходом
        раскладки и на загруженном столе зависит от тайминга.
        """
        from wallgen_app import deskview

        self.win.set_mode("wallfit")
        self.pump(400)
        desk_or_skip(self, self.win)
        stage_w, stage_h = self.win._stage_box()
        self.assertGreater(stage_w, 1, "стадия ещё не имела размера")
        self.win.desk = None
        self.win.deck.set_margin_start(0)
        self.win.deck.set_margin_end(0)
        self.assertIsNotNone(self.win._current_desk(), "стол не вернулся")
        axis = deskview.deck_axis_x(stage_w, stage_h, self.win.desk)
        self.assertEqual(
            (self.win.deck.get_margin_start(), self.win.deck.get_margin_end()),
            deskview.deck_margins(stage_w, axis),
            "после прихода стола поля деки не пересчитаны: ряд останется на центре полосы")

    def test_the_library_sees_the_history_dirs(self):
        """П. 3 в окне: список строится не из четырёх подпапок `wall_dir`."""
        tmp = Path(tempfile.mkdtemp(prefix="wallgen-lib-"))
        self.addCleanup(lambda: os.system(f"rm -rf '{tmp}'"))
        w, h = (self.win.desk.canvas_w, self.win.desk.canvas_h) if self.win.desk else CANVAS
        outside = tmp / "Наследие" / "старые.png"
        outside.parent.mkdir(parents=True)
        with Image.new("RGB", (w, h)) as im:
            im.save(outside, "PNG")
        self.win.cfg = Config(wall_dir=str(tmp / "WallGen"))
        undo = unittest.mock.patch.object(self.gui, "load_state",
                                          lambda: settings.State(history=[{"path": str(outside)}]))
        undo.start()
        self.addCleanup(undo.stop)
        self.win.refresh_library()
        self.assertIn("старые.png", [i.path.name for i in self.win.items],
                      f"ковёр из истории не попал в библиотеку: "
                      f"{[i.path.name for i in self.win.items]}")


class HistoryDirs(EnvCase):
    """П. 3: откуда библиотека знает про папки, которых нет в `wall_dir`."""

    def test_history_gives_unique_parent_dirs_in_first_seen_order(self):
        a, b = self.tmp / "Фото" / "один.png", self.tmp / "Фото" / "два.png"
        c = self.tmp / "Наследие" / "три.png"
        history = [{"path": str(a)}, {"path": str(b)}, {"path": str(c)},
                   {"path": str(a)}, {}, {"path": ""}]
        self.assertEqual(service.history_dirs(history), [a.parent, c.parent],
                         "папки истории не схлопнулись в уникальные по порядку")


class LibrarySources(EnvCase):
    """П. 3: обход `wall_dir` рекурсивно + папки истории, отбор по размеру холста."""

    def png(self, path: Path, size=CANVAS):
        path.parent.mkdir(parents=True, exist_ok=True)
        with Image.new("RGB", size) as im:
            im.save(path, "PNG")

    def setUp(self):
        super().setUp()
        self.cfg = Config(wall_dir=str(self.tmp / "WallGen"))
        self.png(self.cfg.modern_path / "aurora-00000001.png")
        self.png(self.cfg.sliced_path / "Отпуск-1a2b3c4d.png")
        self.png(self.tmp / "WallGen" / "плакат.png")                # плоский legacy
        self.png(self.tmp / "WallGen" / "экспорт" / "готово.png")    # рекурсия
        self.png(self.tmp / "WallGen" / "экспорт" / "черновик.png", (900, 600))
        self.outside = self.tmp / "Наследие"
        self.png(self.outside / "старые.png")
        self.png(self.outside / "сырьё.jpg", (900, 600))
        self.items = service.library(self.cfg, canvas=CANVAS, extra_dirs=[self.outside])
        self.names = sorted(i.path.name for i in self.items)

    def test_finished_walls_come_from_recursion_and_history(self):
        self.assertEqual(set(self.names), {"aurora-00000001.png", "готово.png",
                                          "плакат.png", "Отпуск-1a2b3c4d.png",
                                          "старые.png"},
                         f"библиотека собрала не то: {self.names}")

    def test_a_foreign_size_is_not_a_finished_wall(self):
        self.assertNotIn("черновик.png", self.names)
        self.assertNotIn("сырьё.jpg", self.names)

    def test_the_engine_folders_keep_their_own_rules(self):
        by_name = {i.path.name: i for i in self.items}
        self.assertEqual((by_name["aurora-00000001.png"].kind,
                          by_name["aurora-00000001.png"].mode), ("generated", "modern"))
        self.assertEqual((by_name["Отпуск-1a2b3c4d.png"].kind,
                          by_name["Отпуск-1a2b3c4d.png"].mode), ("sliced", "sliced"))

    def test_new_sources_are_never_generated(self):
        """«Удалить все сгенерированные» не трогает чужие папки — решает `kind`."""
        by_name = {i.path.name: i for i in self.items}
        for name in ("плакат.png", "готово.png", "старые.png"):
            with self.subTest(name=name):
                self.assertNotEqual(by_name[name].kind, "generated",
                                    f"{name} попадёт под prune")

    def test_without_canvas_the_old_behaviour_survives(self):
        """CLI и статус зовут `library()` без холста: по размеру ничего не отсеивается."""
        names = sorted(i.path.name for i in service.library(self.cfg))
        self.assertIn("черновик.png", names)

    def test_a_file_reachable_twice_counts_once(self):
        both = service.library(self.cfg, canvas=CANVAS,
                               extra_dirs=[self.outside, self.tmp / "WallGen"])
        paths = [str(i.path) for i in both]
        self.assertEqual(len(paths), len(set(paths)), f"дубли в библиотеке: {paths}")


DESK_TEST = ("tests.test_owner_edits_2811c.WindowDeck."
             "test_the_deck_lands_on_the_axis_when_the_desk_arrives_late")


class DeckTestSurvivesMissingLayout(unittest.TestCase):
    """Рецензия 8, §9 п. 3: без снятой раскладки тест обязан пропускаться, а не падать.

    Машине без `live-layout.json` (чистый клон, песочница ревьюера) гейт на этом тесте
    давал FAIL вместо SKIP — та же хрупкость, что была снята в fullscreen-тесте
    ожиданием состояния. Проверка идёт подпроцессом: условие «раскладки нет» живёт в
    окружении запуска, а не в настройке окна.
    """

    def test_the_desk_test_skips_when_no_layout_is_present(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        env = dict(os.environ, WALLFIT_MONITORS=str(Path("/tmp") / "wallgen-нет-раскладки"
                                                    / "live-layout.json"))
        proc = subprocess.run([sys.executable, "-m", "unittest", "-v", DESK_TEST],
                              cwd=str(Path(__file__).resolve().parents[1]), env=env,
                              capture_output=True, text=True, timeout=180)
        tail = "\n".join(proc.stderr.splitlines()[-12:])
        self.assertNotIn("FAILED", proc.stderr, f"тест упал без раскладки, а не пропустился:\n{tail}")
        self.assertIn("skipped", proc.stderr, f"пропуска нет — вывод не похож ни на что:\n{tail}")
        self.assertIn("live-layout.json", proc.stderr,
                      f"ветка отказа не печатает измеренную причину:\n{tail}")


if __name__ == "__main__":
    unittest.main()
