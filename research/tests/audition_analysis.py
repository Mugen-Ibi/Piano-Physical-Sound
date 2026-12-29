"""Keep anonymous ratings attached to their WAVs. No recordings or audio device."""
import csv
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import audition


class ListeningTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.key = {name: {"recording": "AB"[i % 2]} for i, name in enumerate(audition.TRIALS)}
        # Opaque, distinct stand-ins for the byte-level identity test.
        for i, name in enumerate(audition.TRIALS):
            (self.folder / (name + ".wav")).write_bytes(bytes([i]))
        self.csv = self.folder / "responses.csv"
        self.answers = self.folder / "answer-key.json"

    def fill(self, legacy=False):
        with self.csv.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.reader(stream))
        for i, row in enumerate(rows[1:]):
            row[1:5] = ["A", "5" if i % 2 == 0 else "2", "1" if i % 2 == 0 else "4", '強い音、"B"\n余韻']
        with self.csv.open("w", encoding="utf-8-sig", newline="") as stream:
            csv.writer(stream).writerows(row[:-1] if legacy else row for row in rows)

    def test_page_and_export(self):
        audition.prepare(self.folder, self.key)
        session = audition.identity(self.folder)
        self.assertEqual(json.loads(self.answers.read_text())["session"], session)
        page = (self.folder / "index.html").read_text(encoding="utf-8")
        self.assertIn(session, page)
        self.assertNotIn("__SESSION_ID__", page)
        with self.assertRaises(ValueError):
            audition.score(self.folder, self.csv)
        self.fill()
        self.assertEqual(audition.score(self.folder, self.csv),
                         dict(correct=6, trials=12, median_naturalness_recording=4.5, median_naturalness_model=1.5))
        with self.assertRaises(FileExistsError):
            audition.prepare(self.folder, self.key)

    def test_wrong_csv_key_and_audio(self):
        audition.prepare(self.folder, self.key, run="development")
        self.assertTrue((self.folder / "audition.html").is_file())
        self.fill()
        data = self.csv.read_bytes()
        session = audition.identity(self.folder).encode()
        self.csv.write_bytes(data.replace(session, b"other", 1))
        with self.assertRaisesRegex(ValueError, "response and answer key"):
            audition.score(self.folder, self.csv)
        self.csv.write_bytes(data)
        key = self.answers.read_bytes()
        self.answers.write_bytes(key.replace(session, b"other"))
        with self.assertRaisesRegex(ValueError, "audio and answer key"):
            audition.score(self.folder, self.csv)
        self.answers.write_bytes(key)
        (self.folder / "trial-04.wav").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "audio and answer key"):
            audition.score(self.folder, self.csv, allow_legacy=True)

    def test_only_old_sets_accept_untagged_answers(self):
        audition.prepare(self.folder, self.key)
        self.fill(legacy=True)
        with self.assertRaises(ValueError):
            audition.score(self.folder, self.csv, allow_legacy=True)
        self.answers.write_text(json.dumps({"trials": self.key}))
        with self.assertRaises(ValueError):
            audition.score(self.folder, self.csv)
        self.assertEqual(audition.score(self.folder, self.csv, allow_legacy=True)["correct"], 6)


if __name__ == "__main__":
    unittest.main()
