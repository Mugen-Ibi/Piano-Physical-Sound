"""Check observer boundaries independently from playing a full history."""

import struct
import unittest

from . import report


def inactive():
    floats = struct.pack("<8f", -0.001, 0.0, 1e-6, 1 / 44100, 50.0, 2.1, 0.1, 0.0)
    words = struct.unpack("<8I", floats)
    peak = [0] * 6 + [*words, 60]
    return [0, 0, 1, 0, 0, 0, 1] + [0] * 15 + peak + peak


class Audit(unittest.TestCase):
    def test_closed(self):
        row = report.read_group(inactive(), [1])
        self.assertEqual(row["reason"], "inactive")
        self.assertEqual(row["error"]["worst"]["decimal_root"], 0)

    def test_bounds(self):
        for index, value in (
            (1, 4),
            (3, 1),
            (5, 1),
            (6, 0),
            (14, 1),
            (22, 0.01),
            (24, 1),
            (25, 88),
            (26, 1),
            (36, 0),
            (51, 109),
        ):
            with self.subTest(index=index), self.assertRaises(ValueError):
                row = inactive()
                row[index] = value
                report.read_group(row, [1])

    def test_950(self):
        raw = struct.unpack("<8I", struct.pack("<8f", 0.009, 0.008, 1e-8, 1 / 48000, 200.0, 2.0, 0.1, 949.0))
        self.assertEqual(report.precise(raw), (950, 1, 1))

    def test_linearized_midpoint(self):
        # With hysteresis zero and a unit spring at 1 mm, the root of
        # (1.5 - .5 F)^2 - F = 0 in the valid range is 1.
        raw = struct.unpack("<8I", struct.pack("<8f", 0.0015, 0.0015, 0.001, 1 / 48000, 1.0, 2.0, 0.0, 0.75))
        root, residual, error = report.precise(raw)
        self.assertAlmostEqual(root, 1.0, places=6)
        self.assertAlmostEqual(error, 0.25, places=6)
        self.assertAlmostEqual(residual, 0.515625, places=6)


if __name__ == "__main__":
    unittest.main()
