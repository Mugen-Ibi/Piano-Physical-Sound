"""Use analytic stereo signals only, no reference files required."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"research/tools"))
import pitch_motion as pm


class MotionTest(unittest.TestCase):
    def test_opposite_polarity(self):
        for rate in (44100, 48000, 96000):
            t = np.arange(2*rate)/rate
            y = np.sin(2*np.pi*440.17*t)*np.exp(-t)
            c, level = pm.track(rate, np.column_stack((y, -y)), np.array([440]), round(rate*.12))
            self.assertAlmostEqual(c.mean(), 1200*np.log2(440.17/440), delta=.0001)
            self.assertLess(np.ptp(c), .0001)
            self.assertAlmostEqual(level[0, -1], -8.68589*44*.04, delta=.001)

    def test_glides(self):
        rate = 48000
        t = np.arange(2*rate)/rate
        # Symmetric glides of 2 Hz per second.
        def take(direction):
            y = np.sin(2*np.pi*(440*t+direction*t*t))
            return pm.track(rate, np.column_stack((y, y)), np.array([440]), round(rate*.12))
        a, b = take(-1), take(1)
        for count, values in pm.measure([a, b]):
            self.assertEqual(count, 1)
            self.assertLess(values[0, 0], 0)
            self.assertGreater(values[1, 0], 0)
            self.assertAlmostEqual(values[0, 1], 1200*np.log2(440.4/440), delta=.02)
            self.assertAlmostEqual(values[1, 2], 2400*np.log2(440.4/440), delta=.02)

    def test_common_mask(self):
        a = np.zeros((2, 3, 45))
        b = a.copy()
        a[1, 1, 1] = -45
        b[1, 2, 1] = -41
        self.assertEqual([r[0] for r in pm.measure([a, b])], [1, 3, 3])
        self.assertIsNone(pm.measure([a, b], low=2)[0])
        self.assertEqual(pm.measure([a, b[:, :2]])[1][0], 2)

    def test_silence(self):
        with self.assertRaises(ValueError):
            pm.analyze(48000, np.zeros((96000, 2)), 69)
        with self.assertRaises(ValueError):
            pm.analyze(48000, np.zeros(96000), 69)
        with self.assertRaises(ValueError):
            pm.track(48000, np.ones((48000, 2)), np.array([440]), 4096)


if __name__ == "__main__":
    unittest.main()
