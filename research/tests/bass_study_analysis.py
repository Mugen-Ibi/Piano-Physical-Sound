"""Deterministic synthetic checks for the R08 frequency and level analysis."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
from bass_study import measure, summarize


class BassStudy(unittest.TestCase):
    def test_partials_and_level(self):
        f, b = 110., .00010
        orders = np.array([1, 2, 3, 4, 8, 16, 25])
        freq = f * orders * np.sqrt((1 + b * orders**2) / (1 + b))
        amplitude = np.array([1., .65, .43, .33, .25, .15, .10])
        for rate in (32000, 44100, 48000, 96000):
            t = np.arange(rate * 2) / rate
            x = np.sin(2*np.pi*t[:, None]*freq) @ amplitude * np.exp(-.7*t)
            stereo = np.column_stack((x, -x))
            cents, result = measure(rate, stereo, 45)
            self.assertLess(abs(cents), 1.)
            expected = 10 * np.log10(amplitude**2 / (amplitude @ amplitude))
            np.testing.assert_allclose(result["early_partial"][orders - 1], expected, atol=.02)
            np.testing.assert_allclose(result["early_nodes"], expected[-3:], atol=.02)
            np.testing.assert_allclose(result["partial_change"][orders - 1], 0, atol=.02)
            centroid = np.average(freq, weights=amplitude**2)
            self.assertAlmostEqual(result["body_centroid_oct"], np.log2(centroid), delta=.01)
            self.assertAlmostEqual(result["body_high"], expected[-1], delta=.02)
            def level(a, z):
                return 10*np.log10((np.exp(-1.4*a)-np.exp(-1.4*z)) / (z-a))
            self.assertAlmostEqual(result["late_level"], level(.9, 1.8) - level(.02, .20), delta=.12)

    def test_reject(self):
        for audio in (np.zeros((96000, 2)), np.zeros((96000, 1)), np.ones((3000, 2)),
                      np.full((96000, 2), np.nan)):
            with self.assertRaises(ValueError):
                measure(48000, audio, 45)

    def test_sign(self):
        pairs = [({"x": np.array([1, 0])}, {"x": np.array([0, 3])})]
        self.assertEqual(summarize(pairs)["x"], [2., 1.])


if __name__ == "__main__":
    unittest.main()
