"""Synthetic checks for the MAPS release diagnostics, no reference data."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import earlyroom as er


class Diagnostics(unittest.TestCase):
    def test_band_energy(self):
        for rate in (44100, 48000):
            t = np.arange(rate//5)/rate
            x = np.sin(2*np.pi*370*t)
            b = er.bands(np.column_stack((x, -x)), rate, 370)
            self.assertAlmostEqual(b[1], .5, places=6)
            self.assertAlmostEqual(b[-1], .5, places=6)
            self.assertLess(b[0]+b[2]+b[3], 1e-6)
            self.assertEqual(len(er.bands(np.column_stack((x, x)), rate, None)), 4)

    def test_dip_and_censoring(self):
        for rate in (44100, 48000):
            x = np.ones((rate*9//10, 2))
            x[:rate//25] = 0
            self.assertEqual(er.crossing(x, rate, 1), 850)
            x[rate//5:] = 0
            self.assertEqual(er.crossing(x, rate, 1), 200)
            with self.assertRaises(ValueError):
                er.crossing(x[:-1], rate, 1)

    def test_gate_only_on_reference(self):
        rows = [dict(ref=dict(bg=[-40], band=[[ref]]), test=dict(band=[[test]]))
                for ref, test in [(-31, 0), (-30, -80), (-27, -21)]]
        s = er.stats(rows, 0, 0)
        self.assertEqual((s['n'], s['mae'], s['bias']), (2, 28, -22))
        self.assertEqual(er.stats(rows, 0, 0, False)['n'], 3)

    def test_reject_other_splits_before_io(self):
        for split in ('check', 'reserve'):
            with self.assertRaises(ValueError):
                list(er.performances(dict(split=split, rows=[])))
        for k in (61, 62):
            row = dict(id='MAPS_ISOL_ST_M_S0_M'+str(k)+'_ENSTDkCl', keys=[k], style='ST')
            with self.assertRaises(ValueError):
                list(er.performances(dict(split='dev', rows=[row]*402)))


if __name__ == '__main__':
    unittest.main()
