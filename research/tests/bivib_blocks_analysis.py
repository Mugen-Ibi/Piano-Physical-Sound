"""Transport-only tests using an invented archive and bytes, no recording access."""
from http.client import IncompleteRead
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from research.datasets import bivib_blocks as b


class Response(BytesIO):
    status = 206

    def __init__(self, data, header):
        super().__init__(data)
        self.headers = {"Content-Range": header}


class Blocks(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = b.bivib.Archive("invented", self.root, 70, "example", "metadata")
        mock = patch.object(b.bivib, "blocks", return_value=[(6, 5, 26, None)])
        mock.start()
        self.addCleanup(mock.stop)

    def test_header_and_length(self):
        def valid(req, timeout):
            self.assertEqual(req.get_header("Range"), "bytes=5-7")
            self.assertEqual(req.get_header("Accept-encoding"), "identity")
            return Response(b"abc", "bytes 5-7/70")

        self.assertEqual(b.receive(self.source, 5, 3, valid)[0], b"abc")
        for code, header, data, exc in ((200, "bytes 5-7/70", b"abc", ValueError),
                                        (206, "bytes 4-6/70", b"abc", ValueError),
                                        (206, "bytes 5-7/70", b"abcd", OSError),
                                        (206, "bytes 5-7/70", b"ab", OSError)):
            def bad(req, timeout):
                stream = Response(data, header)
                stream.status = code
                return stream
            with self.assertRaises(exc):
                b.receive(self.source, 5, 3, bad)
        with self.assertRaises(ValueError):
            b.receive(self.source, 69, 2, valid)

    def test_retry_pause_resume(self):
        calls, waits = [], []

        def simulated(source, start, size):
            calls.append((start, size))
            if len(calls) == 1:
                raise IncompleteRead(b"partial")
            return bytes(range(start, start+size)), 100

        task = dict(fetch=simulated, wait=waits.append, limit=8)
        self.assertFalse(b.stage(self.source, lambda: len(calls) >= 3, **task))
        dest = self.root/"chunk-5.bin"
        self.assertFalse(dest.exists())
        self.assertEqual(waits, [4, 1, 1])
        self.assertTrue(b.stage(self.source, lambda: False, **task))
        self.assertEqual(calls, [(5, 8), (5, 8), (13, 8), (21, 8), (29, 2)])
        self.assertEqual(dest.read_bytes(), bytes(range(5, 31)))
        self.assertFalse(list(b.missing(self.source)))

    def test_local_damage_is_never_replaced(self):
        b.cache_piece(self.root, 3, b"abcd")
        part = next(self.root.glob("*.part"))
        part.write_bytes(b"xbcd")
        with self.assertRaises(ValueError):
            b.read_piece(self.root, 3, 4)
        dest = self.root/"chunk-5.bin"
        dest.write_bytes(b"abcd")
        with self.assertRaises(ValueError):
            list(b.missing(self.source))
        with self.assertRaises(ValueError):
            b.combine(dest, b"xbcd", 4)
        self.assertEqual(dest.read_bytes(), b"abcd")


if __name__ == "__main__":
    unittest.main()
