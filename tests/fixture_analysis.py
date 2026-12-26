"""R36b. Dimensional contact checks in the original laboratory units."""
from dataclasses import replace
import math
import unittest

import numpy as np

from research.experiments.material import fixture as f
from research.experiments.material import trace_fixture as trace


class Fixture(unittest.TestCase):
    def test_effective_mass_is_only_added_to_test(self):
        a, b = (f.graded_rig(1, add) for add in (0, 37.5))
        self.assertAlmostEqual(b.mass, a.mass + .0375)
        self.assertEqual(replace(b, mass=a.mass), a)
        self.assertEqual(f.Hammer.graded(1), a)
        self.assertAlmostEqual(f.MM_PER_PIXEL * 229, .8)
        for value in (-1, float("inf"), float("nan")):
            with self.assertRaises(ValueError):
                f.graded_rig(15, value)

    def test_linear_limit(self):
        m = f.Hammer(20, 1., .01, 1., 0., .001, 40.)
        r = f.independent(m)
        w = math.sqrt(m.f0 / 10.)
        self.assertAlmostEqual(r["duration_ms"], math.pi / w, places=6)
        self.assertAlmostEqual(r["force"], m.f0 / w, places=6)
        self.assertAlmostEqual(r["peak_mm"], 1 / w, places=6)
        self.assertAlmostEqual(r["turn_work_Nmm"], 5., places=6)
        self.assertAlmostEqual(r["net_work_Nmm"], 0., places=6)
        near = f.independent(replace(m, epsilon=1.e-8))
        self.assertAlmostEqual(near["force"], r["force"], places=6)

    def test_lag_vs_dimensional(self):
        r = f.test_case(14, 37.5)
        for k, bound in f.LIMITS.items():
            self.assertLess(r["errors"][k], bound)
        self.assertLess(r["primary"]["peak_mm"], r["energy_bound_mm"])
        self.assertGreater(r["primary"]["end_mm"], 0.)

    def test_work_ends_at_reversal(self):
        # Peak force is before maximum displacement. Two vertical points
        # and one unloading segment should not count as incident energy.
        h = replace(f.graded_rig(1, 0.), mass=.001, speed=1.)
        points = np.array([[0., 0.], [.25, 8.], [.5, 6.], [.5, 4.], [.125, 0.]])
        path = points / [trace.DX, trace.DY] + [trace.X0, trace.Y0]
        result = trace.metrics(path, h)
        self.assertAlmostEqual(result["turn_work_Nmm"], 2.75)
        self.assertAlmostEqual(result["net_work_Nmm"], 2.)
        self.assertAlmostEqual(result["added_g"], 4.5)
        self.assertAlmostEqual(result["force_peak_mm"], .25)
        self.assertAlmostEqual(result["width_at_max_N"], 2.)
        with self.assertRaisesRegex(ValueError, "reversal"):
            trace.metrics(path[:3], h)

    def test_stroke_must_match_and_connect(self):
        start = (trace.X0, trace.Y0)
        turn = (trace.X0 + 100, trace.Y0 + 300)
        end = (trace.X0 + 25, trace.Y0)

        def line(a, b):
            return [(a, b"m"), (b, b"l"), ((), b"S")]

        up, down = line(start, turn), line(turn, end)
        self.assertTrue(np.array_equal(trace.combine(2 * up + 2 * down, 0, 2, True),
                                       [start, turn, end]))
        with self.assertRaisesRegex(ValueError, "Repeated strokes"):
            trace.combine(up + down, 0, 1, True)
        with self.assertRaisesRegex(ValueError, "Broken curve"):
            trace.combine(up + line(start, end), 0, 2, False)


if __name__ == "__main__":
    unittest.main()
