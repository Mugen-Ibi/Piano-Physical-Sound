"""No edits to the working copy, no replacing original file hashes with normalized hashes."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from research.framework import source_bytes as source


class OriginalText(TestCase):
    def test_exact(self):
        for raw in (b"a\r\nb\n", b"\n\r\n\nlast\r", b"\r\n\r\n", b"abc\nx\r\n", b"a\r\nb"):
            clean = raw.replace(b"\r\n", b"\n")
            item = source.recipe(clean, raw)
            self.assertEqual(source.apply(clean, item), raw)
            with self.assertRaises(ValueError):
                source.apply(clean + b" ", item)
        self.assertIsNone(source.recipe(b"abc", b"abc"))
        for clean, raw in ((b"\0\n", b"\0\r\n"), (b"a\n", b"b\r\n"), (b"x\n", b"x\r")):
            with self.assertRaises(ValueError):
                source.recipe(clean, raw)

    def test_export(self):
        with (
            TemporaryDirectory() as folder,
            mock.patch.object(source, "tree", side_effect=lambda rev: {"dirs/f": b"x\n", "g": b"y"}),
        ):
            raw = {"dirs/f": b"x\r\n", "g": b"y"}
            record = {
                "schema": 1,
                "files": 2,
                "revision": "id",
                "changes": {"dirs/f": source.recipe(b"x\n", raw["dirs/f"])},
                "raw": source.fingerprint(raw),
            }
            out = Path(folder) / "new"
            self.assertEqual(source.restore(record), raw)
            self.assertFalse(out.exists())
            self.assertEqual(source.restore(record, out), raw)
            self.assertEqual((out / "dirs/f").read_bytes(), raw["dirs/f"])
            with self.assertRaises(FileExistsError):
                source.restore(record, out)
            with self.assertRaises(ValueError):
                source.restore(dict(record, raw="wrong"), out / "other")
            self.assertFalse((out / "other").exists())
