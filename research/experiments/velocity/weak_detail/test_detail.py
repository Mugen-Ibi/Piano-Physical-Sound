"""Signal controls and aggregation checks independent of all development recordings."""

import unittest

import numpy as np

from . import features as f
from . import report


def example(rate, key, start=0.08, delta=0, duration=0.8):
    t = np.arange(round(rate * duration)) / rate
    hz = f.nominal(key) * 2 ** (delta / 1200)
    wave = np.sin(2 * np.pi * hz * t) * (t >= start)
    return np.stack([wave, -0.75 * wave], axis=1)


class Onset(unittest.TestCase):
    def test_silence(self):
        for rate in (44100, 48000, 96000):
            x = np.zeros((rate, 2))
            self.assertIsNone(f.peak(x, rate, 0, 84))
            self.assertEqual(f.pitched(x, rate, 0, f.nominal(84)), [None, None])

    def test_interrupt(self):
        for rate in (44100, 48000, 96000):
            y = example(rate, 84)
            y[round(0.02 * rate)] = [2, 1]
            for t in f.pitched(y, rate, 0, f.nominal(84)):
                self.assertAlmostEqual(t, 0.08, delta=0.004)
            self.assertEqual(f.pitched(y, rate, 0, 2 * f.nominal(84)), [None, None])
            q = f.early_level(y, rate, 0.02, 0.08)
            self.assertLess(q, -15.0)

    def test_shift(self):
        rate = 44100
        a = example(rate, 84, 0.288, duration=1.0)
        b = example(rate, 84, 0.312, duration=1.0)
        for left, right in zip(
            f.pitched(a, rate, 0.3, f.nominal(84)), f.pitched(b, rate, 0.3, f.nominal(84)), strict=True
        ):
            self.assertAlmostEqual(right - left, 0.024, delta=0.0011)
        a[100] = 6
        pos = f.positions(a, rate, 0.3, 0.211)
        self.assertEqual(pos[0][0], round(0.211 * rate))
        self.assertEqual(pos[1][0], round(0.3 * rate))
        self.assertGreaterEqual(pos[2][0], round(0.288 * rate))

    def test_pitch(self):
        for rate in (44100, 48000, 96000):
            for key in (40, 69, 102):
                for delta in (-26, 0, 34):
                    cents = f.peak(example(rate, key, start=0, delta=delta), rate, 0, key)
                    self.assertAlmostEqual(cents, delta, delta=0.14)

    def test_existing_b1(self):
        y = example(48000, 87, start=0.040, duration=1.0)
        old = f.compare.obs.measure(y, 48000, 0.0, aux=True)
        expected = f.sensitivity.extract(y, 48000, old)
        actual, _ = f.windows(f.common.highpass(48000, y), 48000, 0, old["start"])
        np.testing.assert_allclose(np.array(list(actual.values())), expected[:, :3], rtol=0, atol=1e-12)


class Comparisons(unittest.TestCase):
    def test_thresholds_are_specific_to_the_high_attack(self):
        changes = [[0.10, 0.10, 0.10], [0.50, 0.11, 0.09], [0.51, 0.10, 0.12]]
        for band in ("all", "bass", "mid", "high"):
            alerts = report.over_limit(changes, band)
            self.assertEqual(alerts, [[False] * 3, [band != "high", True, False], [True, False, True]])
        with self.assertRaises(ValueError):
            report.over_limit(changes, "unknown")

    def test_common_keys(self):
        stats = report.errors(
            [[[x] for x in row] for row in ([0, 2, 1, 3, -4], [1, 2, None, 2, 3], [-1, -3, 0, -4, 1])]
        )
        self.assertEqual(stats["common"], 2)
        self.assertEqual(stats["available"], [3, 3, 2, 3, 3])
        self.assertEqual(stats["change"], [[0], [-1], [1], [1]])
        self.assertEqual(stats["worse"], [[0], [0], [2], [1]])
        empty = report.errors([[[None]] * 5])
        self.assertEqual(empty, {"available": [0] * 5, "common": 0})

    def test_gain(self):
        rows = []
        for mul in [1, 0.02, 0.001]:
            y = example(48000, 76) * mul
            rows.append(f.pitched(y, 48000, 0, f.nominal(76)))
        self.assertTrue(all(row == rows[0] for row in rows))


if __name__ == "__main__":
    unittest.main()
