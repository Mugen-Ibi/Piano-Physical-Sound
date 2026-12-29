"""Offline checks for the stereo partial-envelope comparison."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import voicing


class VoicingTest(unittest.TestCase):
    def test_channels_decay_and_gain(self):
        for rate in (32000, 44100, 48000, 96000, 192000):
            with self.subTest(rate=rate):
                t = np.arange(2 * rate) / rate
                # Anti-phase second partial vanishes entirely in mono.
                first = np.sin(2 * np.pi * 880 * t)
                second = .5 * np.sin(2 * np.pi * 1770 * t) * np.exp(-2 * t)
                stereo = np.column_stack((first + second, first - second))
                result = voicing.analyze(rate, stereo, 81)
                scaled = voicing.analyze(rate, .07 * stereo[:, ::-1], 81)
                for name in result:
                    np.testing.assert_allclose(result[name], scaled[name], atol=.001)
                for i, (a, b) in enumerate(zip(voicing.EDGES_MS, voicing.EDGES_MS[1:])):
                    expected = 20 * np.log10(.5 * np.exp(-.001 * (a + b)))
                    self.assertAlmostEqual(result["h2"][i] - result["h1"][i], expected, delta=.08)

    def test_windows_scored_before_aggregation(self):
        x = np.zeros(11)
        y = x.copy()
        y[5:7] = [-3, 3]
        a = dict(h1=x, h2=x, total=x)
        b = dict(h1=x, h2=y, total=x)
        report = voicing.summarize([dict(key=k, ref=a, model=b) for k in (72, 81)])
        self.assertEqual(report["summary_db"]["upper"]["h2_ring"], dict(mae=3, bias=0))
        self.assertEqual(report["summary_db"]["lower"]["h2_late"]["mae"], 0)

    def test_invalid(self):
        x = np.zeros((96000, 2))
        for bad in (x, x[:, 1], x + np.nan, x[:1000]):
            with self.assertRaises(ValueError):
                voicing.analyze(48000, bad, 72)
        for split, keys in (("dev", [72]), ("holdout", [70, 73, 76, 79, 82, 85, 88, 72]),
                            ("all", []), ("dev", [72, 72])):
            report = dict(layers=["f=102"], split=split, recordings=[dict(key=k, velocity=102) for k in keys])
            with self.assertRaises(ValueError):
                voicing.measure(report, Path(), Path())


if __name__ == "__main__":
    unittest.main()
