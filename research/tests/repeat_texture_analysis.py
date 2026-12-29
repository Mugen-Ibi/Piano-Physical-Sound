"""Non-musical impulses and seeded noise for repeated-stroke diagnostics."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import repeat_texture as r


class RepeatTexture(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(14)

    def test_delay_invariant_to_level(self):
        x = self.rng.standard_normal((1200, 2))
        for lag in (-r.SEARCH, -1, 0, 25, 239, r.SEARCH):
            y = np.zeros((1200+2*r.SEARCH, 2))
            y[r.SEARCH+lag:r.SEARCH+lag+len(x)] = x*.29
            z = r.correlation(x, y)
            self.assertAlmostEqual(z['lag_ms'], lag/32)
            self.assertAlmostEqual(z['wide'], 1.)
            if abs(lag) > r.NARROW:
                self.assertLess(z['narrow'], .15)
            else:
                self.assertAlmostEqual(z['narrow'], 1.)
        y[:] = 0.
        self.assertEqual(r.correlation(x, y), dict(wide=0., narrow=0., lag_ms=0.))
        with self.assertRaises(ValueError):
            r.correlation(x, y[:-1])

    def test_common_lag_uses_both_channels(self):
        x = self.rng.standard_normal((1280, 2))
        z = r.correlation(x, np.pad(x[:, ::-1], ((r.SEARCH, r.SEARCH), (0, 0))))
        self.assertLess(z['wide'], .15)

    def test_rate_and_time(self):
        steps = np.linspace(.6, .12, 15)
        times = np.cumsum(steps)
        notes = [(t, t+.06, 70, 43) for t in times]
        for rate in (44100, 48000):
            impulse = self.rng.standard_normal((round(.020*rate), 2))*.025
            x = np.zeros((int(6.3*rate), 2))
            for j, t in enumerate(times):
                k = round((t+.003+.005*(j!=0))*rate)
                x[k:k+len(impulse)] += impulse*(1. if j==0 else .5)
            z = r.extract(rate, x, notes, .0)
            hits = z['4000-11000']['start']
            self.assertEqual(len(hits), 15)
            self.assertEqual(len(z['4000-11000']['release']), 3)
            self.assertAlmostEqual(hits[1]['change'], -6.0206, delta=.04)
            self.assertAlmostEqual(hits[1]['lag_ms'], 5., delta=.06)
            self.assertGreater(hits[1]['wide'], .78)
            self.assertLess(hits[1]['narrow'], .25)
            with self.assertRaises(ValueError):
                r.extract(rate, x, notes[:-1], 0.)
            with self.assertRaises(ValueError):
                r.extract(rate, x, [(*notes[0][:3], 1), *notes[1:]], 0.)

    def test_reference_mask_and_recording_weight(self):
        def stroke(v, snr):
            return dict(wide=v, narrow=v, lag_ms=0, change=0., aligned_change=0., snr=snr)

        def run(real, test):
            return dict(start=real), dict(start=test)
        rows = []
        for snr, result in [([12, 2, 12], .85), ([20, 16, 21], .65), ([1, 23, 22], .95)]:
            x, y = run([stroke(1., s) for s in snr], [stroke(result, 2) for _ in snr])
            rows.append(dict(real=dict(band=x), test=dict(band=y)))
        group = r.report(rows)['band']['start']['first3']
        self.assertEqual(group['n'], 2)
        self.assertAlmostEqual(group['wide']['mae'], .25)
        self.assertEqual(group['wide']['mean'], [1., .75])


if __name__ == '__main__':
    unittest.main()
