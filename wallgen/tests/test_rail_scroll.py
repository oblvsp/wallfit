"""Колесо над полем рельса прокручивает страницу, а не меняет значение поля.

Измерено 28.11.2026 живым окном на собранном столе: три щелчка вниз указателем над
«якорь» дали `golden`, а рельс не сдвинулся ни на пиксель; те же пять щелчков над
обычным полем сдвинули страницу на четыре строки. Разница в том, что
`Gtk.ComboBoxText` обрабатывает scroll-event сам и наружу его не выпускает, поэтому
у поля-списка колесо нужно отобрать и отдать скроллу рельса. Иначе до низа страницы
на том же «потолке растяжения» не доползти, а рецепт тихонько портится.

Путь обычного поля здесь не проверяется: `widget.emit` зовёт обработчики одного
виджета и не идёт по цепочке родителей, а его как раз и делает главный цикл событий.
Для поля с полем ничего не нужно — оно и так наружу отдаёт, что и было снято живьём.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from wallgen_app import gui  # noqa: E402  # сначала gui: он зовёт require_version("3.0")
from gi.repository import Gdk, Gio, Gtk  # noqa: E402
from tests.test_window_sizing import _walk  # noqa: E402


class RailScrollTest(unittest.TestCase):
    seq = 0

    def setUp(self):
        if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            self.skipTest("нет графической сессии")

    def make_window(self, height=700):
        RailScrollTest.seq += 1
        holder = {}
        app = Gtk.Application(
            application_id=f"ru.wallgen.test.scroll{RailScrollTest.seq}",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )

        def on_activate(active_app):
            win = gui.MainWindow(active_app)
            win.show_all()
            win.resize(1500, height)
            holder["win"] = win
            active_app.quit()

        app.connect("activate", on_activate)
        app.run([])
        for _ in range(20):
            while Gtk.events_pending():
                Gtk.main_iteration()
        self.addCleanup(holder["win"].destroy)
        return holder["win"]

    def scroll(self, widget, direction=Gdk.ScrollDirection.DOWN):
        event = Gdk.Event.new(Gdk.EventType.SCROLL)
        event.direction = direction
        # устройство обязательно: без него пересланное событие рвёт Gdk-CRITICAL,
        # и в логе прогона не отличить тестовый артефакт от настоящей беды.
        seat = Gdk.Display.get_default().get_default_seat()
        if seat:
            event.device = seat.get_pointer()
        widget.emit("scroll-event", event)

    def adjustment(self, win):
        return win.rail_scroll.get_vadjustment()

    def test_the_rail_really_has_somewhere_to_go(self):
        """Без диапазона проверка ниже — пустая: колесо нечему крутить."""
        win = self.make_window()
        adj = self.adjustment(win)
        self.assertGreater(adj.get_upper() - adj.get_page_size(), 0)

    def test_every_choice_field_in_the_rail_gives_the_wheel_to_the_page(self):
        win = self.make_window()
        combos = [w for w in _walk(win.rail, Gtk) if isinstance(w, Gtk.ComboBoxText)]
        self.assertGreaterEqual(len(combos), 3)
        for combo in combos:
            with self.subTest(field=combos.index(combo)):
                adj = self.adjustment(win)
                before, picked = adj.get_value(), combo.get_active_id()
                self.scroll(combo)
                self.assertEqual(combo.get_active_id(), picked,
                                 "колесо переписало поле вместо прокрутки")
                self.assertGreater(adj.get_value(), before,
                                   "колесо над полем не прокрутило страницу")

    def test_wheel_up_at_the_top_stays_put(self):
        win = self.make_window()
        adj = self.adjustment(win)
        combo = win.slice_fields["gravity"]
        picked = combo.get_active_id()
        for _ in range(5):
            self.scroll(combo, Gdk.ScrollDirection.UP)
        self.assertEqual(adj.get_value(), 0)
        self.assertEqual(combo.get_active_id(), picked)


if __name__ == "__main__":
    unittest.main()
