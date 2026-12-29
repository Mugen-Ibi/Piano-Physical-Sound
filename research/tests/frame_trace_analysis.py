"""R33c controls, including destructive interference and limited output."""
import unittest

import numpy as np

from research.experiments import frame_trace as probe


class ComponentsTest(unittest.TestCase):
    def setUp(self):
        t = (np.arange(probe.FRAMES)-probe.LEAD)/probe.RATE
        x = np.column_stack([np.sin(2*np.pi*f*t) for f in (87., 98.)])
        self.x = .1*x*(t >= 0)[:, None]

    def test_closed_mixture_with_cancellation(self):
        parts = np.stack([self.x, -.5*self.x, .25*self.x])
        out = np.asarray(parts.sum(0), dtype=np.float32)
        level = probe.closure(parts, out)
        self.assertEqual(level["status"], "ok")
        self.assertLess(level["rms_ratio"], 1.e-7)
        residual = probe.sensitivity(parts)
        self.assertLess(residual["direct_error"], 1.e-10)
        estimates = residual["measurements"]
        self.assertEqual(set(estimates), set(map(str, probe.SHIFTS)))
        terms = estimates["0"]["terms"][0]
        np.testing.assert_allclose(np.array(terms)/terms[0], [1., .25, .0625, -1., .5, -.25],
                                   atol=1.e-10)
        self.assertLess(estimates["0"]["power"][0], estimates["5"]["power"][0])

    def test_limiter_nonfinite_and_nonclosure(self):
        parts = np.stack([self.x, .5*self.x, self.x])
        out = np.asarray(parts.sum(0), dtype=np.float32)
        self.assertEqual(probe.closure(parts, out+.01)["status"], "residual")
        out[2, 0] = 3.e-5
        self.assertEqual(probe.closure(parts, out)["status"], "residual")
        out[2, 0] = .72
        self.assertEqual(probe.closure(parts, out)["status"], "nonlinear")
        out[2, 0] = np.nan
        with self.assertRaises(ValueError):
            probe.closure(parts, out)
        parts[1] *= 20
        self.assertEqual(probe.closure(parts, self.x)["status"], "nonlinear")

    def test_held_negative_control(self):
        z = np.zeros_like(self.x)
        r = probe.sensitivity(np.stack((self.x, z, self.x)))
        for measurement in r["measurements"].values():
            self.assertAlmostEqual(measurement["db"], r["measurements"]["0"]["db"])
            for row in measurement["terms"]:
                self.assertEqual((row[1], row[3], row[5]), (0, 0, 0))

    def test_shift_has_no_tail_wrap(self):
        y = np.zeros_like(self.x)
        y[0] = 1
        y[-1] = 2
        for n in (2, 5):
            later = probe.shift(y, n)
            earlier = probe.shift(y, -n)
            self.assertEqual(later[n*48, 0], 1)
            self.assertEqual(earlier[-n*48-1, 0], 2)
            self.assertEqual(later.sum(), 2)
            self.assertEqual(earlier.sum(), 4)
        np.testing.assert_array_equal(y, probe.shift(y, 0))
        with self.assertRaises(ValueError):
            probe.shift(y, 1)


if __name__ == "__main__":
    unittest.main()
