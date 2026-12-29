"""Synthetic checks for the spatial dev comparison. No external recordings."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import projection as p


class Projection(unittest.TestCase):
    def test_swap_and_gain(self):
        fs = 44100
        rng = np.random.default_rng(51)
        x = rng.normal(size=(3*fs, 2))
        x[:, 0] += .5*x[:, 1]
        x[:, 1] *= .3
        a = p.extract(fs, x)
        b = p.extract(fs, -x[:, ::-1]*.2)
        d = p.distance(a, b)
        self.assertEqual(len(d), 13)
        self.assertLess(max(map(abs, d.values())), 1e-7)

    def test_lag(self):
        for fs in (44100, 48000, 96000):
            frame = np.zeros((fs//50, 2))
            n = int(p.LAG_SECONDS*fs)
            frame[100, 0] = 1
            frame[100+n, 1] = -2
            self.assertAlmostEqual(p.peak(frame, fs), 1)
            self.assertAlmostEqual(p.peak(frame[::-1], fs), 1)
            frame[:, 1] = np.roll(frame[:, 1], 1)
            self.assertAlmostEqual(p.peak(frame, fs), 0)

    def test_reference_gate(self):
        a, b = np.zeros((2, 5, 5, 4))
        a[0, 0] = [.5, .5, 0., .5]
        b[0, 0] = [.1, .1, .1, 0.]
        b[0, 1] = [.4, .4, -.4, 0.]
        d = p.distance((a, .32), (b, .66))
        self.assertNotIn('body_width', d)
        self.assertAlmostEqual(d['attack_peak'], .34)
        self.assertAlmostEqual(d['attack_imag'], 1)
        self.assertAlmostEqual(d['attack_real'], 1)
        self.assertAlmostEqual(d['attack_magnitude'], 0)
        self.assertAlmostEqual(d['attack_balance'], 0)
        self.assertAlmostEqual(d['attack_mono'], 10*np.log10(2))

    def test_groups(self):
        items = [(30, 35, {'attack_width': (.2, .3)}),
                 (30, 99, {'attack_width': (.3, .2)}),
                 (81, 99, {'attack_width': (.1, .3)})]
        a = p.strata(items)
        self.assertEqual(set(a), {'low', 'high', 'pp', 'ff'})
        self.assertEqual(a['low']['attack_width']['keys'], 1)
        self.assertEqual(a['low']['attack_width']['n'], 2)
        self.assertEqual(a['ff']['attack_width']['keys'], 2)

    def test_steps(self):
        x = np.eye(2)
        a = None, 48000, x
        self.assertAlmostEqual(p.step_change(a, (None, 48000, x*2)), 20*np.log10(2))
        with self.assertRaises(ValueError):
            p.step_change(a, (None, 44100, x))

    def test_silent(self):
        with self.assertRaises(ValueError):
            p.peak(np.zeros((900, 2)), 44100)


if __name__ == '__main__':
    unittest.main()
