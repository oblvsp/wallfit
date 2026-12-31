"""Активация приложения: повторный запуск поднимает существующее окно, а не множит окна.

Поймано приёмкой установки 31.12.2026 на DeskMini: приложение — уникальный
`Gtk.Application`, поэтому второй запуск `/usr/bin/wallgen-gui` не создаёт процесс,
а будит висящий первый. `do_activate` при этом каждый раз строил новый `MainWindow`,
и в дереве X оказывалось два окна `WallStudio` на один процесс; убить по pid,
полученному из запуска, было нельзя — тот процесс выходил сам, а окно оставалось
живым 7 ч 47 мин.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _gtk():
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        from gi.repository import Gio, GLib, Gtk  # noqa: F401
    except Exception:
        return None
    return Gio, GLib, Gtk


class AppActivationTest(unittest.TestCase):
    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")
        mods = _gtk()
        if mods is None:
            self.skipTest("нет PyGObject/Gtk 3.0")
        self.Gio, self.GLib, self.Gtk = mods
        from wallgen_app import gui

        self.gui = gui

    def run_app(self, activations):
        """Запустить приложение и вызвать активацию `activations` раз.

        Классовый обработчик (`do_activate`) отрабатывает раньше подключённого,
        поэтому счётчик в подключённом видит уже построенное окно — ровно то,
        что видит пользователь при повторном запуске.
        """
        AppActivationTest.seq += 1
        Gtk, Gio = self.Gtk, self.Gio
        app_id = f"ru.wallgen.test.activate{AppActivationTest.seq}"
        state = {"n": 0, "windows": []}

        class App(self.gui.WallGenApp):
            def __init__(self):
                # application_id у приложения постоянный, а тесту нужен свой
                # экземпляр без D-Bus-регистрации чужого инстанса.
                Gtk.Application.__init__(
                    self, application_id=app_id,
                    flags=Gio.ApplicationFlags.NON_UNIQUE,
                )

        app = App()

        def snapshot():
            """Снимок после активации: классовый `do_activate` отрабатывает позже
            подключённого обработчика, поэтому в самом обработчике окно ещё не видно."""
            state["windows"].append(list(app.get_windows()))
            if len(state["windows"]) < activations:
                app.activate()
            else:
                app.quit()
            return False

        def on_activate(active_app):
            state["n"] += 1
            self.GLib.idle_add(snapshot)

        app.connect("activate", on_activate)
        app.run([])
        self.addCleanup(self._destroy, app)
        return app, state

    @staticmethod
    def _destroy(app):
        for win in app.get_windows():
            win.destroy()

    # ------------------------------------------------------------------ тесты

    def test_first_activation_builds_exactly_one_window(self):
        app, state = self.run_app(1)
        self.assertEqual(len(state["windows"][0]), 1,
                         "первая активация обязана дать ровно одно окно")
        self.assertIsInstance(state["windows"][0][0], self.gui.MainWindow)

    def test_second_activation_does_not_build_a_second_window(self):
        """Второй запуск того же приложения не добавляет окно.

        До правки здесь было 2: `do_activate` строил новый `MainWindow` на каждую
        активацию, и в дереве X висело два окна на один процесс.
        """
        app, state = self.run_app(2)
        self.assertEqual(state["n"], 2, "вторая активация не дошла до обработчика")
        self.assertEqual(len(state["windows"][1]), 1,
                         f"после второй активации окон {len(state['windows'][1])}, "
                         "а должно быть одно")

    def test_second_activation_reuses_the_same_window(self):
        app, state = self.run_app(2)
        first = state["windows"][0][0]
        second = state["windows"][1][0]
        self.assertIs(second, first, "повторная активация показала другое окно")

    def test_reused_window_is_visible(self):
        """Поднятие существующего окна не должно его спрятать: окно видно и активно."""
        app, state = self.run_app(2)
        win = state["windows"][1][0]
        self.assertTrue(win.get_visible(), "окно после повторной активации скрыто")


if __name__ == "__main__":
    unittest.main()
