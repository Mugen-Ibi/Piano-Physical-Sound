"""Synthetic-only checks for R21 diagnostics."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import flexplate as fp


class FlexPlate(unittest.TestCase):
    def test_complex_projection(self):
        rng = np.random.default_rng(21)
        x = rng.normal(size=(258, 2)) + 1j*rng.normal(size=(258, 2))
        y = x*np.exp(1j*rng.normal(size=(258, 1)))
        self.assertAlmostEqual(fp.mismatch(y, x), 0.)
        self.assertAlmostEqual(fp.mismatch(x[:, ::-1].conj()*[1, -1], x), 1.)
        self.assertAlmostEqual(fp.mismatch(x, 0*x), 1.)

    def test_linear_combinations(self):
        x = np.zeros((128, 8, 2))
        x[7, 0, 0] = x[11, 1, 1] = 1
        x[:, 2:] = (x[:, :1] - x[:, 1:2])*.5
        stats = fp.transfer(x)
        self.assertEqual(stats['onset_samples'][:2], [7, 11])
        for values in stats['bands'].values():
            self.assertLess(max(values['real_two']), 1.e-12)
            np.testing.assert_allclose(values['complex_own'], .5)

    def test_midpoint_power(self):
        x = np.zeros((128, 14, 2))
        x[9] = 1
        for band in fp.midpoints(x).values():
            self.assertAlmostEqual(band['linear']['mae'], 0)
            self.assertAlmostEqual(band['power']['bias'], 10*np.log10(2))

    def test_indicators(self):
        x = np.broadcast_to(np.array([1., 2., .2, .4]), (5, 8, 4)).copy()
        a = fp.indicators(dict(field=x))
        x[:, :, [0, 1]] = x[:, :, [1, 0]]
        x[:, :, 3] *= -1
        b = fp.indicators(dict(field=x))
        for name, values in a.items():
            np.testing.assert_allclose(values, b[name])
        np.testing.assert_allclose(10**(a['width']/10)+10**(a['mono']/10), 1.)


if __name__ == '__main__':
    unittest.main()
