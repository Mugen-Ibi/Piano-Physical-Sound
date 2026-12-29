"""Signal and selection controls for the R23 bass diagnostic. Offline only."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import bass_detail as bass


class BassDetail(unittest.TestCase):
    def test_antiphase_partial_and_decay(self):
        for rate in (32000, 44100, 48000, 96000):
            t = np.arange(round(1.5*rate))/rate - .15
            y = np.where(t >= 0, np.cos(2*np.pi*110*t) +
                         .1*np.exp(-3*t)*np.sin(2*np.pi*2470*t), 0.)
            a = bass.measure(rate, np.column_stack((y, -y)), .15, 33)
            z = np.array(a['level'])
            self.assertAlmostEqual(z[2, 1]-z[0, 1], -20*np.log10(np.e)*3*.16, places=3)
            self.assertGreater(a['concentration'][0][1], 12)
            self.assertLess(z[0, 2], -90)
            self.assertTrue(np.isfinite(z).all())

    def test_spread_and_power(self):
        rate = 48000
        t = np.arange(round(.16*rate))/rate
        def frame(*hz):
            x = sum(np.cos(2*np.pi*f*t) for f in hz)/np.sqrt(len(hz))
            return bass.spectrum(rate, np.column_stack((x, -x)))
        a, b, c = frame(3200)
        x, y, z = frame(3200, 3500)
        self.assertAlmostEqual(a, x, places=5)
        self.assertAlmostEqual(b[2], y[2], places=5)
        self.assertAlmostEqual(c[2]-z[2], 10*np.log10(2), places=3)

    def test_reference_gate_and_single_key(self):
        def record(points):
            return dict(level=[[a]*5 for a in points], background=[-50]*5,
                        concentration=[[1]*5 for _ in points])
        rows = [dict(key=24, real=record([-10, -25, -47, -22, -25]),
                     old=record([-20, -36, -95, -31, -36]),
                     new=record([-40, -55, -50, -52, -55]))]
        z = bass.summary(rows, 10)['2-8']
        self.assertEqual(z['decay']['mae'], [1, 0])
        self.assertEqual(z['decay']['n'], 12)
        self.assertIsNone(z['decay']['ci95'])
        self.assertEqual(z['dip']['n'], 0)
        self.assertEqual(bass.summary(rows, None)['2-8']['decay']['n'], 16)
        rows[0]['real']['background'] = None
        self.assertFalse(bass.summary(rows, 10))

    def test_cue_and_window_length(self):
        rate = 44100
        t = np.arange(int(.16*rate))/rate
        x = np.sin(2*np.pi*2016*t)+.5*np.cos(2*np.pi*2523*t)
        first = np.column_stack((x, -x))
        cue = bass.cue(rate, first, np.zeros((1, 2)))
        self.assertEqual(cue['peaks_hz'][:2], [2016, 2523])
        self.assertIsNone(cue['earlier_background'])
        self.assertAlmostEqual(cue['levels']['2100'], 10*np.log10(.2), places=3)
        self.assertAlmostEqual(cue['levels']['1900'], 0., places=3)

    def test_key_clusters(self):
        result = bass.score([[1, 2], [1, 2], [3, 2]], [24, 24, 27])
        self.assertEqual(result['n'], 3)
        self.assertEqual(result['keys'], 2)
        self.assertAlmostEqual(result['change'], 1/3, places=4)
        self.assertEqual(result['ci95'], [-1, 1])

    def test_rejection(self):
        with self.assertRaises(ValueError):
            list(bass.cases('reserve'))
        with self.assertRaises(ValueError):
            list(bass.cases('b1'))
        with self.assertRaises(ValueError):
            bass.measure(48000, np.zeros((60000, 2)), 0, 30)
        with self.assertRaises(ValueError):
            bass.spectrum(48000, np.ones((4096, 1)))
        with self.assertRaises(ValueError):
            bass.spectrum(48000, np.full((4096, 2), np.nan))
        with self.assertRaises(ValueError):
            bass.measure(48000, np.zeros((12000, 2)), 0, 33, True)


if __name__ == '__main__':
    unittest.main()
