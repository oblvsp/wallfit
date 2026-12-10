"""Манифест свипа: последняя строка решает, отказ — не авария, чужой src не кадр."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from wallgen_app import ai

BLOB = b"\xff\xd8fake jpeg"
SHA = hashlib.sha256(BLOB).hexdigest()
JOB = ai.Job("f01L-base", 1, "sun", "L", "base", "4:5", "p", "p", None, "raw/f01L-base.jpg")


def row(job="f01L-base", status="ok", sha=SHA, src="https://gc.cdn.giga.chat/x.jpg", **kw):
    out = {"job": job, "status": status, "src": src, "sha256": sha, "w": 1824, "h": 2272,
           "bytes": len(BLOB), "ts": 1, "ms": 1000, "reason": "", "attempt": 1}
    out.update(kw)
    return out


class Manifest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._dir.cleanup)
        self.tmp = Path(self._dir.name)
        self.raw = self.tmp / "raw"
        self.raw.mkdir()
        self.manifest = self.tmp / "manifest.jsonl"

    def write(self, *rows):
        self.manifest.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    def frame(self, *rows, file=True):
        self.write(*rows)
        if file:
            (self.raw / "f01L-base.jpg").write_bytes(BLOB)
        return ai.read_manifest(self.manifest)

    def test_last_row_per_job_wins(self):
        frames = self.frame(row(status="refused", sha=""), row(status="ok"), file=False)
        (self.raw / "f01L-base.jpg").write_bytes(BLOB)
        self.assertEqual(frames["f01L-base"].status, "ok")
        self.assertEqual(frames["f01L-base"].sha256, SHA)

    def test_refused_then_ok_counts_as_done(self):
        frames = self.frame(row(status="refused", sha=""),
                            row(status="refused", sha="", attempt=2),
                            row(status="ok", attempt=3))
        self.assertTrue(ai.is_done(frames["f01L-base"], self.raw))

    def test_missing_file_means_not_done(self):
        frames = self.frame(row(), file=False)
        self.assertFalse(ai.is_done(frames["f01L-base"], self.raw))

    def test_sha_mismatch_means_not_done(self):
        frames = self.frame(row(sha=hashlib.sha256("другое".encode("utf-8")).hexdigest()))
        self.assertFalse(ai.is_done(frames["f01L-base"], self.raw))

    def test_foreign_host_is_not_a_frame(self):
        frames = self.frame(row(src="https://example.com/x.jpg"))
        self.assertFalse(frames["f01L-base"].cdn)
        self.assertFalse(ai.is_done(frames["f01L-base"], self.raw))

    def test_pending_skips_done_jobs(self):
        frames = self.frame(row())
        self.assertEqual(ai.pending([JOB], frames, self.raw), [])

    def test_counts_separates_refused_from_failed(self):
        jobs = [JOB,
                ai.Job("f01L-ref", 1, "sun", "L", "ref", "4:5", "p", "p",
                       "raw/f01L-base.jpg", "raw/f01L-ref.jpg"),
                ai.Job("f01C-base", 1, "sun", "C", "base", "16:9", "p", "p",
                       None, "raw/f01C-base.jpg"),
                ai.Job("f01C-ref", 1, "sun", "C", "ref", "16:9", "p", "p",
                       "raw/f01C-base.jpg", "raw/f01C-ref.jpg")]
        self.write(row(status="refused", sha=""))
        (self.raw / "f01C-base.jpg").write_bytes(BLOB)
        self.manifest.write_text(
            self.manifest.read_text(encoding="utf-8")
            + json.dumps(row(job="f01L-ref", status="failed", reason="timeout", sha="")) + "\n"
            + json.dumps(row(job="f01C-base", sha=hashlib.sha256(BLOB).hexdigest())) + "\n",
            encoding="utf-8")
        got = ai.counts(jobs, ai.read_manifest(self.manifest), self.raw)
        self.assertEqual(got, {"jobs": 4, "ok": 1, "refused": 1, "failed": 1, "missing": 1})

    def test_absent_manifest_means_everything_missing(self):
        got = ai.counts([JOB], ai.read_manifest(self.tmp / "нет.jsonl"), self.raw)
        self.assertEqual(got["missing"], 1)
        self.assertEqual(got["ok"], 0)


if __name__ == "__main__":
    unittest.main()
