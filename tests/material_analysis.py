"""Independent analytic limits on the continuous anvil reference."""
from math import pi, sqrt
import unittest

import numpy as np

from research.experiments.material import bench
from research.experiments.material.reference import Material


class MaterialTest(unittest.TestCase):
    def test_single_linear_spring(self):
        m = Material(.01, 80., 1., .75, 0., 1.)
        ana = m.solve()
        w = sqrt(1000*m.K/m.mass)
        v = ana.values
        self.assertAlmostEqual(v["duration"], pi/w, places=10)
        self.assertAlmostEqual(v["force"], m.speed*m.mass*w, places=8)
        self.assertAlmostEqual(v["restitution"], 1., places=9)
        self.assertAlmostEqual(v["impulse"], 2*m.mass*m.speed, places=10)
        samples = ana.averaged_force(48000, 150)
        self.assertAlmostEqual(samples.sum()/48000, v["impulse"], places=12)
        self.assertFalse(samples[-1])
        self.assertFalse(any(samples < -1.e-10))

    def test_energy_power_and_time_scale(self):
        for p in (1.24, 2.35, 3.05):
            m = Material(.004, 400., p, .15, 0., 1.)
            v = m.solve("DOP853").values
            self.assertAlmostEqual(v["peak_mm"], m.length, places=8)
            self.assertAlmostEqual(v["restitution"], 1., places=8)
            self.assertAlmostEqual(v["force"], m.force, places=7)
            self.assertAlmostEqual(v["end_mm"], 0., places=9)

    def test_internal_loss_and_early_detach(self):
        d = Material(.008, 200., 2.5, 2., 1., .0002)
        v = d.solve().values
        self.assertTrue(0. < v["restitution"] < 1.)
        self.assertTrue(0. < v["end_mm"] < v["peak_mm"] < d.length)
        self.assertAlmostEqual(v["impulse"], d.mass*d.speed*(1+v["restitution"]))
        ref = d.solve("DOP853")
        for name, x in v.items():
            self.assertAlmostEqual(x, ref.values[name], delta=abs(x)*1.e-7)

    def test_trace_and_parameter_changes(self):
        d = Material(.008, 200., 2.5, 1., 0., 1., .04)
        ref = d.solve()
        shape = ref.averaged_force(48000, 1024)
        t = dict(rate=48000, **ref.values)
        same = ref.error(t, shape)
        for score in same.values():
            self.assertEqual(score, 0.)
        self.assertAlmostEqual(ref.error(t, .8*shape)["waveform_l1"], .2)
        with self.assertRaises(ValueError):
            Material(.004, 100., 2., 1., .5, .1, .2)
        with self.assertRaises(ValueError):
            Material(np.nan, 100., 2., 1., 0., .1)

    def test_grid(self):
        grid = list(bench.grid())
        self.assertEqual(len(grid), 4125)
        self.assertEqual(len(set(grid)), len(grid))
        self.assertEqual(sum(scheme == -1 for k, v, fs, scheme, e, g in grid), 165)

    def test_force_support_preserves_late_start_and_zero_gap(self):
        t = dict(first=1, last=3, rate=88200, duration=3/88200)
        samples = np.array([0., 2.e-5, 0., 4.e-5, 0.])
        bench.check_support(t, samples)
        for change in (dict(first=0), dict(last=2), dict(duration=2/88200)):
            with self.assertRaisesRegex(ValueError, "contact interval"):
                bench.check_support(t | change, samples)
        with self.assertRaisesRegex(ValueError, "contact interval"):
            bench.check_support(t, np.zeros_like(samples))


if __name__ == "__main__":
    unittest.main()
