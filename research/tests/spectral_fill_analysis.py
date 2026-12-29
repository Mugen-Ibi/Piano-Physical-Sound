"""Controlled spectra and selection invariants for attack diagnostics."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import spectral_fill as sf


def signal(fs=48000):
    rng = np.random.default_rng(4)
    t = np.arange(fs)/fs
    tone = np.sin(2*np.pi*1364*t)
    x = np.stack((tone, .62*tone), axis=1)
    return (t[:, None] >= .12)*x + rng.normal(size=x.shape)*.03


class SpectralFill(unittest.TestCase):
    def test_spectrum(self):
        for sr in (44100, 48000, 96000):
            n = sr//8
            tone = np.sin(2*np.pi*1360*np.arange(n)/sr)
            frames = np.column_stack((tone, -tone))
            p = sf.spectrum(sr, frames, .5)
            self.assertAlmostEqual(p[0, 2], 0, delta=.001)
            self.assertLess(p[2, 2], -65)
            x = np.random.default_rng(8).standard_normal(frames.shape)
            q = sf.spectrum(sr, x, 1.)
            self.assertAlmostEqual(np.sum(10**(q[0]/10)), (14000-60)/(sr/2), delta=.025)
            self.assertTrue(np.all(q[2, 2:] > -10))

    def test_unity_gain_and_channels(self):
        x = signal()
        a = sf.measure(48000, x, .12)
        b = sf.measure(48000, -.2*x[:, ::-1], .12)
        self.assertEqual(a, b)
        c = sf.measure(48000, x[4800:], .02)
        self.assertIsNone(c['background'])
        with self.assertRaises(ValueError):
            sf.measure(48000, x[24000:], .12)
        with self.assertRaises(ValueError):
            sf.measure(48000, np.zeros_like(x), .12)

    def test_fixed_mask(self):
        a = sf.measure(48000, signal(), .12)
        b = sf.measure(48000, signal(), .12)
        a['background'] = [0.]*7
        b['background'] = [-150.]*7
        run = sf.summarize([dict(real=a, old=b, new=b), dict(real=b, old=a, new=b)])
        values = run['0-32']['1000-1800']
        self.assertEqual(values['above']['floor']['n'], 1)
        self.assertEqual(values['all']['fill']['n'], 2)
        self.assertEqual(values['above']['total']['change'], 0.)


if __name__ == '__main__':
    unittest.main()
