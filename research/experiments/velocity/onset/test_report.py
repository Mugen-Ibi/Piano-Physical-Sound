"""Unit checks independent of recording access."""

import unittest

import numpy as np

from . import report as r
from . import sensitivity as s


class Windows(unittest.TestCase):
    def test_window_choices(self):
        p = np.zeros(560)
        p[8] = 0.07
        p[20] = 0.23
        p[80:100] = 1
        p[250:430] = 0.6
        p[510:530] = 1
        points = s.intervals(p, p * p, 1000, 0.03)
        self.assertEqual(points, ((30, 50), (20, 40), (8, 28), (80, 100), (80, 100), (80, 250)))

    def test_incomplete(self):
        with self.assertRaises((ValueError, RuntimeError)):
            s.intervals(np.ones(490), np.ones(490), 1000, 0.0)
        with self.assertRaises((ValueError, RuntimeError)):
            s.intervals(np.zeros(510), np.zeros(510), 1000, 0.0)


class Paired(unittest.TestCase):
    def setUp(self):
        self.x = np.zeros((3, 1 + len(s.MODELS), len(s.NAMES), len(s.FIELDS)))

    def test_pair_before_median(self):
        self.x[:, 0, :, 1] = np.array([10.0, 1.0, 2.0])[:, None]
        self.x[:, 1, :, 1] = np.array([12.0, 5.0, 1.0])[:, None]
        self.x[:, 2, :, 1] = np.array([11.0, 6.0, 1.0])[:, None]
        m = r.paired(self.x, 0, 0)
        self.assertEqual(m["signed"][0, 1], 2.0)
        self.assertEqual(m["absolute"][0, 1], 2.0)
        self.assertEqual(m["difference"][1, 1], -1.0)
        self.assertEqual(m["paired_difference"][1, 1], 0.0)
        self.assertEqual(m["closer"][1, 1], 1)
        self.assertEqual(m["worse"][1, 1], 1)

    def test_separate_sides_and_unrounded_limits(self):
        self.x[:, 2, :, :3] = s.LIMITS
        self.x[:, 2, :, 1] += 1e-9
        self.x[:, 2, 2, 0] += 1e-9
        self.x[:, 0, 2, 0] = 0.5
        y = r.evaluate(self.x)
        self.assertEqual(len(y["scenarios"]), 14)
        self.assertEqual(y["status"][1], ["mixed", "all", "none"])
        self.assertEqual(y["above"][1], [1, 14, 0])
        self.assertEqual(y["scenarios"]["synth.q06"]["difference"][1][0], 0.5)
        self.assertEqual(y["scenarios"]["real.q06"]["difference"][1][0], -0.5)
        self.assertFalse(y["scenarios"]["both.q06"]["above"][1][0])

    def test_rejects_drift(self):
        for data in (self.x[:0], self.x[:, :-1], self.x * np.nan):
            with self.assertRaises((ValueError, RuntimeError)):
                r.evaluate(data)
        self.x[0, 0, 1, 0] = 0.2
        with self.assertRaises((ValueError, RuntimeError)):
            r.evaluate(self.x)


if __name__ == "__main__":
    unittest.main()
