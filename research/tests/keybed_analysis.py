"""Synthetic tests for the attack audit, independent of any piano recording."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import keybed
from ensemble import RATE


class KeybedTest(unittest.TestCase):
    def test_band_energy(self):
        for rate in (44100, 48000, 96000):
            t = np.arange(rate) / rate
            string = np.cos(2*np.pi*440*t)
            body = .1*np.cos(2*np.pi*96*t)
            x = np.column_stack((string+body, string-body))
            result = keybed.tone(rate, x)
            self.assertAlmostEqual(result["80_120_hz_200_450_ms"], 10*np.log10(.01/1.01), delta=.1)
            # A mono fold-down cancels this out-of-phase component.
            mono = keybed.tone(rate, x, mono=True)
            self.assertLess(mono["80_120_hz_200_450_ms"], -60)
            with self.assertRaises(ValueError):
                keybed.tone(rate, np.zeros_like(x))
            with self.assertRaises(ValueError):
                keybed.tone(rate, x[:200])

    def test_grouping(self):
        notes = [(0, .20, 54), (.3, .4, 63), (.6, .85, 67), (.6, .75, 71),
                 (.8, .9, 75), (1., 1.07, 64), (1.08, 1.10, 64), (1.4, 1.8, 55),
                 (11.95, 12.1, 88)]
        # Early notes are excluded for preceding bass, overlap or proximity.
        events = list(keybed.eligible(reversed(notes)))
        self.assertEqual([(s, n) for s, n, _ in events], [(.6, 2), (1.4, 1)])
        self.assertEqual(list(keybed.eligible(notes, 1.5)), [])
        self.assertEqual(list(keybed.eligible([])), [])
        with self.assertRaises(ValueError):
            list(keybed.eligible([(0, 1, 109)]))

    def test_width_and_coverage(self):
        t = np.arange(RATE) / RATE
        y = np.cos(2*np.pi*100*t)
        stereo = np.column_stack((y, .5*y))
        events = [(.3, 1, .125), (.6, 2, .3)]
        first, last = keybed.passage(stereo, events)
        self.assertAlmostEqual(first[0]["side_80_120_hz"], -10, delta=.03)
        self.assertAlmostEqual(first[0]["rise_80_120_hz"], 0., delta=.03)
        self.assertNotIn("100_150_ms", first[1])
        self.assertAlmostEqual(last[1]["150_200_ms"], 0., delta=.1)
        with self.assertRaises(ValueError):
            keybed.stats([(0., np.nan)])


if __name__ == "__main__":
    unittest.main()
