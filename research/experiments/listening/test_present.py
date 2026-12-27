"""Exercise the public-only pilot interface without reading or synthesizing private recordings."""

import base64
import csv
import tempfile
import unittest
from pathlib import Path

from . import present


class Presentation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "unit1"
        for block, size in present.SIZES.items():
            parent = self.folder / block
            public = parent / "public"
            public.mkdir(parents=True)
            with (parent / "responses.csv").open("x", encoding="utf8", newline="") as dest:
                w = csv.writer(dest)
                w.writerow(present.FIELDS)
                for i in range(1, size + 1):
                    w.writerow([f"{i:03d}", "", "", "", block])
                    (public / f"{i:03d}.wav").write_bytes(f"test-only-{block}-{i}".encode())
        (self.folder / "screen/public/questions.csv").write_text(
            "trial,question\n" + "".join(f"{i:03d},質問{i}\n" for i in range(1, 5)), encoding="utf8"
        )

    def test_order_and_stop(self):
        go = present.next_event
        with self.assertRaises(ValueError):
            go(self.folder, 5)
        with self.assertRaises(FileNotFoundError):
            go(self.folder, 1, "A", "test")
        event = go(self.folder, 1)
        self.assertEqual(event["question"], "質問1")
        self.assertEqual(base64.b64decode(event["wav"]), b"test-only-screen-1")
        with self.assertRaises(FileExistsError):
            go(self.folder, 1)
        self.assertTrue(go(self.folder, 1, "INVALID", "missing")["stop"])
        with self.assertRaises(ValueError):
            go(self.folder, 2)

    def test_public_only(self):
        for i in range(1, 19):
            event = present.next_event(self.folder, i)
            self.assertEqual(i, event["n"])
            answer = present.next_event(self.folder, i, "A" if i % 2 else "B", '理由,聴取"例')
            self.assertEqual(answer, {"recorded": i, "stop": i == 18})
            with self.assertRaises(ValueError):
                present.next_event(self.folder, i, "B", "replacement")
        self.assertEqual(len(present.verify(self.folder)), 36)
        original = self.folder / "task/responses.csv"
        original.write_text(original.read_text(encoding="utf8").replace("理由", "改変", 1), encoding="utf8")
        with self.assertRaises(ValueError):
            present.verify(self.folder)

    def test_substitution(self):
        present.next_event(self.folder, 1)
        (self.folder / "screen/public/001.wav").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            present.next_event(self.folder, 1, "A", "test")
