"""R36. Limits, original units and independent reference variables."""
from dataclasses import replace
from math import pi, sqrt
import unittest

import numpy as np

from research.experiments.material.published import Hammer
from research.experiments.material.reference import Material


class HereditaryTests(unittest.TestCase):
    def test_parameters_and_domain(self):
        first, last = (Hammer.graded(n) for n in (1, 88))
        self.assertAlmostEqual(first.mass, .0110001)
        self.assertAlmostEqual(last.mass, .0053364)
        self.assertAlmostEqual(first.tau, .00000270009)
        self.assertAlmostEqual(last.power, 5.02)
        self.assertAlmostEqual(last.speed, .497)
        self.assertAlmostEqual(last.epsilon, .997144)
        self.assertAlmostEqual(last.stiffness/last.f0, .002856)
        for value in (-1, 0, 1.5, 89):
            with self.assertRaises(ValueError):
                Hammer.graded(value)
        with self.assertRaises(ValueError):
            replace(last, epsilon=1.)
        with self.assertRaises(ValueError):
            replace(first, speed=np.inf)

    def test_equilibrium_scale(self):
        for key in (1, 14, 32, 45, 60, 75, 88):
            d = Hammer.graded(key)
            self.assertAlmostEqual(d.stiffness*d.length**(d.power+1)/(d.power+1), 500*d.mass*d.speed**2)
            self.assertAlmostEqual(1000*d.time*d.speed, d.length)

    def test_linear_elastic(self):
        a = Hammer(1, .4, .007, 1., 0., .00025, 160.)
        ref = a.solve()
        self.assertAlmostEqual(ref.values['duration'], pi*sqrt(.007/160000), places=11)
        self.assertAlmostEqual(ref.values['restitution'], 1., places=9)
        self.assertEqual(ref.averaged_force(44100, 70).shape, (70,))

    def test_elastic_limit_matches_independent_method(self):
        a = Hammer(42, 3., .008, 3.5, 0., .0003, 200.)
        v = Material(a.mass, a.f0, a.power, a.speed, 0., 1.).solve('DOP853')
        ref = a.solve()
        for name, x in v.values.items():
            self.assertAlmostEqual(x, ref.values[name], delta=1.e-7*(1+abs(x)))

    def test_history_against_internal_lag(self):
        a = Hammer.graded(75)
        ref = a.solve()
        self.assertTrue(0 < ref.values['restitution'] < 1)
        self.assertTrue(0 < ref.values['end_mm'] < ref.values['peak_mm'])
        direct = a.solve(check=True)
        for name, x in ref.values.items():
            self.assertAlmostEqual(x, direct.values[name], delta=1.e-7*(1+abs(x)))
        for n in (44100, 88200, 192000):
            force = ref.averaged_force(n, 1200)
            self.assertAlmostEqual(force.sum()/n, ref.values['impulse'], places=12)
            np.testing.assert_allclose(force, direct.averaged_force(n, 1200), atol=1.e-5)


if __name__ == '__main__':
    unittest.main()
