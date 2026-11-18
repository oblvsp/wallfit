"""Откат обязан проверить файл, а не повереть строке из gsettings (§7)."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import desktop, service, settings


class RestoreGuard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="wallgen-restore-")
        self.addCleanup(self.tmp.cleanup)
        self.state = Path(self.tmp.name) / "state.json"
        self.patch = mock.patch.object(settings, "STATE_PATH", self.state)
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.calls = []
        self.spy = mock.patch.object(
            desktop, "restore_uri", lambda uri: self.calls.append(uri))
        self.spy.start()
        self.addCleanup(self.spy.stop)

    def write_state(self, uri):
        self.state.write_text('{"original_uri": %s}' % ('null' if uri is None else '"%s"' % uri),
                              encoding="utf-8")

    def test_missing_file_refuses_before_gsettings(self):
        self.write_state("file:///tmp/takogo-fayla-net.png")
        with self.assertRaises(RuntimeError) as ctx:
            service.restore_original()
        self.assertIn("/tmp/takogo-fayla-net.png", str(ctx.exception))
        self.assertEqual(self.calls, [], "gsettings всё равно записали")

    def test_existing_file_restores(self):
        live = Path(self.tmp.name) / "was.png"
        live.write_bytes(b"\x89PNG")
        self.write_state(live.as_uri())
        uri = service.restore_original()
        self.assertEqual(uri, live.as_uri())
        self.assertEqual(self.calls, [live.as_uri()])

    def test_no_uri_at_all_still_refuses(self):
        self.write_state(None)
        with mock.patch.object(desktop, "legacy_original_uri", lambda: None):
            with self.assertRaises(RuntimeError):
                service.restore_original()
        self.assertEqual(self.calls, [])
