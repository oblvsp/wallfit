"""Применение фона под KDE Plasma: диспетчер стола и запись через D-Bus.

`dbus` подменяется модулем-двойником: сеансовая шина в юнит-тестах недоступна,
а сигнатуры методов взяты из замера на DeskMin (plasmashell, 30.12.2026).
"""

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import desktop


class _UInt32(int):
    pass


class _String(str):
    pass


class _Dictionary(dict):
    def __init__(self, values, signature=None):
        super().__init__(values)
        self.signature = signature


class _DBusException(Exception):
    pass


def _fake_dbus_module():
    return mock.MagicMock(
        UInt32=_UInt32,
        String=_String,
        Dictionary=_Dictionary,
        exceptions=mock.MagicMock(DBusException=_DBusException),
    )


class FakeShell:
    """Двойник org.kde.PlasmaShell: wallpaper/setWallpaper/evaluateScript."""

    def __init__(self, screens: int, image: str = "", fill_mode: int = 2):
        self.screens = screens
        self.state = {n: {"Image": image, "FillMode": fill_mode} for n in range(screens)}
        self.calls = []

    def evaluateScript(self, script: str):
        assert script == "desktops().length", script
        return _String(str(self.screens))

    def wallpaper(self, screen):
        index = int(screen)
        if index >= self.screens:
            return _Dictionary({"Image": None})
        return _Dictionary({k: _String(v) if k == "Image" else _UInt32(v)
                            for k, v in self.state[index].items()})

    def setWallpaper(self, plugin, params, screen):
        self.calls.append((str(plugin), int(screen), dict(params)))
        index = int(screen)
        self.state[index] = {str(k): (str(v) if k == "Image" else int(v))
                             for k, v in params.items()}


class BackendDetection(unittest.TestCase):
    def test_env_kde_wins_over_probe(self):
        with mock.patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "KDE"}, clear=False):
            self.assertEqual(desktop.backend(), "plasma")

    def test_env_cinnamon(self):
        with mock.patch.dict("os.environ", {"XDG_CURRENT_DESKTOP": "X-Cinnamon"}, clear=False):
            self.assertEqual(desktop.backend(), "cinnamon")

    def test_without_env_probes_session_bus(self):
        # Запуск из systemd или ssh: переменной нет, решает владелец имени на шине.
        blank = {"XDG_CURRENT_DESKTOP": "", "XDG_SESSION_DESKTOP": ""}
        with mock.patch.dict("os.environ", blank, clear=False), \
                mock.patch.object(desktop, "_plasma_available", return_value=True):
            self.assertEqual(desktop.backend(), "plasma")
        with mock.patch.dict("os.environ", blank, clear=False), \
                mock.patch.object(desktop, "_plasma_available", return_value=False):
            self.assertEqual(desktop.backend(), "cinnamon")

    def test_probe_survives_absent_dbus(self):
        with mock.patch.object(desktop, "_plasma_bus", side_effect=ImportError):
            self.assertFalse(desktop._plasma_available())


class PlasmaApply(unittest.TestCase):
    def setUp(self):
        self.shell = FakeShell(screens=1)
        self._hold(mock.patch.dict(sys.modules, {"dbus": _fake_dbus_module()}))
        self._hold(mock.patch.object(desktop, "_plasma_shell", return_value=self.shell))
        self._hold(mock.patch.object(desktop, "backend", return_value="plasma"))

    def _hold(self, cm):
        cm.start()
        self.addCleanup(cm.stop)

    def test_sets_stretch_and_reads_back(self):
        path = Path("/tmp/wallgen-tests/холст.png")
        uri = desktop.apply_picture(path)
        self.assertEqual(uri, path.as_uri())
        plugin, screen, params = self.shell.calls[0]
        self.assertEqual(plugin, "org.kde.image")
        self.assertEqual(screen, 0)
        self.assertEqual(str(params[_String("Image")]), uri)
        # 0 = Stretch: холст уже равен bounding box, кроп сдвинул бы миллиметры.
        self.assertEqual(int(params[_String("FillMode")]), desktop.FILL_STRETCH)

    def test_every_screen_gets_the_canvas(self):
        self.shell.screens = 2
        self.shell.state[1] = {"Image": "", "FillMode": 2}
        uri = desktop.apply_picture(Path("/tmp/wallgen-tests/холст.png"))
        self.assertEqual(sorted(n for _, n, _ in self.shell.calls), [0, 1])
        for _, _, params in self.shell.calls:
            self.assertEqual(str(params[_String("Image")]), uri)

    def test_readback_mismatch_raises(self):
        with mock.patch.object(desktop, "_plasma_uri", return_value=""), \
                self.assertRaises(RuntimeError) as caught:
            desktop.apply_picture(Path("/tmp/wallgen-tests/холст.png"))
        self.assertIn("фон не применился", str(caught.exception))

    def test_current_uri_and_path(self):
        self.shell.state[0]["Image"] = "file:///home/<user>/%D0%BE%D0%B1%D0%BE%D0%B8/a.png"
        self.assertEqual(desktop.current_uri(), self.shell.state[0]["Image"])
        self.assertEqual(desktop.current_path(), Path("/home/<user>/обои/a.png"))

    def test_screen_without_wallpaper_reads_empty(self):
        self.shell.state[0]["Image"] = ""
        self.assertEqual(desktop.current_uri(), "")
        self.assertIsNone(desktop.current_path())

    def test_restore_returns_owner_fill_mode(self):
        old = "file:///home/<user>/обои/прежний.png"
        got = desktop.restore_uri(old)
        self.assertEqual(got, old)
        params = self.shell.calls[0][2]
        self.assertEqual(str(params[_String("Image")]), old)
        # Откат не оставляет чужое фото растянутым: FillMode возвращается к
        # собственному default Плазмы (2 = PreserveAspectCrop).
        self.assertEqual(int(params[_String("FillMode")]), desktop.FILL_CROP)

    def test_apply_keeps_stretch_after_restore(self):
        desktop.restore_uri("file:///home/<user>/обои/прежний.png")
        uri = desktop.apply_picture(Path("/tmp/wallgen-tests/холст.png"))
        self.assertEqual(uri, self.shell.state[0]["Image"])
        self.assertEqual(int(self.shell.calls[1][2][_String("FillMode")]), desktop.FILL_STRETCH)


class CinnamonPathUnchanged(unittest.TestCase):
    def test_apply_sets_spanned_and_verifies(self):
        uri = Path("/tmp/wallgen-tests/холст.png").as_uri()
        calls = []

        def fake_run(cmd, check=False, timeout=10):
            calls.append(cmd)
            out = f"'{uri}'" if cmd[:2] == ["gsettings", "get"] else ""
            return mock.Mock(returncode=0, stdout=out, stderr="")

        with mock.patch.object(desktop, "backend", return_value="cinnamon"), \
                mock.patch.object(desktop, "_run", side_effect=fake_run):
            self.assertEqual(desktop.apply_picture(Path("/tmp/wallgen-tests/холст.png")), uri)
        self.assertIn(["gsettings", "set", desktop.SCHEMA, desktop.OPTIONS, "spanned"], calls)


if __name__ == "__main__":
    unittest.main()
