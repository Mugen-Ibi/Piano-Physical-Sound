"""Local, synthetic archive and transport tests. No live network or audio assets."""
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
import lzma
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import bivib as b


class Bivib(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.a = replace(b.UPRIGHT, root=Path(tmp.name))
        (self.a.root/'open').mkdir()

    def test_split(self):
        self.assertNotEqual(b.UPRIGHT.root, b.GRAND.root)
        self.assertNotEqual(b.UPRIGHT.prefix, b.GRAND.prefix)
        for archive, last in [(b.UPRIGHT, 437124376), (b.GRAND, 423259216)]:
            self.assertEqual(archive.part_at(b.PART)[1:], (0, b.PART))
            self.assertEqual(archive.part_at(archive.size-1)[1:], (last-1, last))
            for invalid in (-1, archive.size):
                with self.assertRaises(ValueError):
                    archive.part_at(invalid)
        with self.assertRaises(ValueError):
            b.get(self.a, b.PART-5, 6, self.a.root/'no', True)

    def test_keys(self):
        self.assertEqual(b.parse('A0_12_22.wav'), (21, 12))
        self.assertEqual(b.parse('C8_111_127.wav'), (108, 111))
        self.assertEqual(b.parse('C#4_56_66.wav'), (61, 56))
        for name in ('C0_12_22.wav', 'C8_111_121.wav', '../A4_12_22.wav', 'A4_15_25.wav'):
            with self.assertRaises(ValueError):
                b.parse(name)

    def test_filter_and_integrity(self):
        # Minimal non-musical surrogate RIFF headers with different payloads.
        raw = [b'RIFF1234WAVE'+bytes([i])*16 for i in [1, 2]]
        files = [(prefix+'C4_34_44.wav', len(d), zlib.crc32(d))
                 for prefix, d in zip([b.GRAND.prefix, self.a.prefix], raw)]
        data = lzma.compress(b''.join(raw), format=lzma.FORMAT_RAW, filters=[
            {'id': lzma.FILTER_DELTA, 'dist': 6}, {'id': lzma.FILTER_LZMA2, 'dict_size': 1 << 24}])
        (self.a.root/'chunk-64.bin').write_bytes(data)
        x = b.extract(self.a, (6, 64, len(data), files), False)
        self.assertEqual(x['packed_sha256'], sha256(data).hexdigest())
        self.assertEqual(len(x['files']), 1)
        path = self.a.root/'open/60-34.wav'
        self.assertEqual(path.read_bytes(), raw[1])
        path.write_bytes(raw[0])
        with self.assertRaisesRegex(ValueError, 'changed'):
            b.extract(self.a, (6, 64, len(data), files), False)
        files[0] = (*files[0][:2], 0)
        with self.assertRaisesRegex(ValueError, 'CRC'):
            b.extract(self.a, (6, 64, len(data), files), False)

    def test_timeout_subdivision(self):
        size = 4*1024*1024
        path = self.a.root/'chunk-32.bin'
        path.with_suffix('.left.bin').write_bytes(b'a'*size)
        path.with_suffix('.right.bin').write_bytes(b'b'*size)
        with patch.object(b, 'urlopen', side_effect=TimeoutError('simulated')) as call:
            result = b.get(self.a, 32, 2*size, path, True)
            self.assertEqual(call.call_count, 1)
        self.assertEqual(result, b'a'*size+b'b'*size)
        self.assertEqual(b.get(self.a, 32, 2*size, path, False), result)
        with self.assertRaises(ValueError):
            b.get(self.a, 32, size, path, False)


if __name__ == '__main__':
    unittest.main()
