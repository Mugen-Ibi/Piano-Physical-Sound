import math
import unittest

import numpy as np
from scipy.special import beta

from . import spectrum as s


class Reference(unittest.TestCase):
    def test_elastic(self):
        for i in (1.0, 1.24, 2.65, 3.1):
            h = s.Hammer(0.01, 200, i, 0.0)
            n = i + 1
            speed = 1.3
            a = h.travel(speed)
            result = s.continuous(h, speed)
            self.assertFalse(result["hold"])
            self.assertAlmostEqual(result["rebound"], 1, places=8)
            self.assertLess(abs(result["compression_m"] / a - 1), 1e-8)
            self.assertLess(abs(result["duration_s"] / (2 * a / speed * beta(1 / n, 0.5) / n) - 1), 1e-8)
            self.assertAlmostEqual(result["impulse_Ns"], 2 * h.kg * speed, 10)
            self.assertLess(abs(result["integral_rel"][1]), 1e-7)
            self.assertEqual(result["loss_fraction"], 0.0)

    def test_damping(self):
        d = s.Hammer(0.012, 90.0, 2.35, 0.12)
        row = s.continuous(d, 5)
        self.assertLess(row["rebound"], 1.0)
        self.assertGreater(row["loss_fraction"], 0.0)
        self.assertLess(abs(row["loss_fraction"] + row["rebound"] ** 2 - 1), 1e-7)
        self.assertLess(row["residual"], 1e-7)
        self.assertFalse(row["hold"])

    def test_half_sine(self):
        T = 0.0017
        x, weights = s.quadrature(96)
        freq = np.array([21.0, 241.0, 671.0, 1137.0, 2021.0, 7321.0])
        a = math.pi / T
        w = 2 * math.pi * freq
        expected = w * abs(a * (1 + np.exp(-1j * w * T)) / (a * a - w * w))
        pulses = T * weights * np.sin(math.pi * x)
        np.testing.assert_allclose(s.transform(T * x, pulses, freq), expected, atol=1e-11, rtol=1e-12)
        f, v, edge = s.peak(T * x, pulses)
        self.assertFalse(edge)
        g, u, edge = s.peak(T * x + 0.019, pulses)
        self.assertFalse(edge)
        self.assertLess(abs(f - g), 0.001)
        self.assertLess(abs(u / v - 1), 1e-11)

    def test_invalid(self):
        with self.assertRaises(ValueError):
            s.Hammer(0.012, -1.0, 2.0, 0.1)
        for bad in ([1.0, -1.0], [0.0, 0.0], [np.inf, 0.0]):
            with self.assertRaises(ValueError):
                s.peak([0.0, 0.001], bad)
        self.assertTrue(s.peak(np.array([0.0, 1e-8]), np.ones(2))[-1])
