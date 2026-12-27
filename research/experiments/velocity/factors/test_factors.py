"""Regression fixtures for complete factor combinations without audio or history."""

import itertools
import unittest

import numpy as np

from research.framework import factorial

from . import report, split, study


class SmallDesign(unittest.TestCase):
    def test_main_and_pair(self):
        x = np.array([[0, 0], [1, -3], [2, 4], [5, 9]], dtype=float)
        f = factorial.decompose(x)
        np.testing.assert_array_equal(f["single"], [[1, -3], [2, 4]])
        np.testing.assert_array_equal(f["pair"][0, 1], [2, 8])
        np.testing.assert_array_equal(f["mean"], [[2, 1], [3, 8]])

    def test_high_order(self):
        x = np.zeros((16, 3, 5))
        x[-1] = 8.0
        t = report.table(x)
        self.assertEqual(t["single"]["median"], [[0.0] * 5] * 4)
        self.assertEqual(t["share"]["median"], [[2.0] * 5] * 4)
        self.assertEqual(t["pairs"]["median"], [[2.0] * 5] * 6)
        self.assertEqual(t["above"], [[3] * 3] * 6)
        self.assertEqual(t["grouped"]["median"], [8.0] * 5)

    def test_averaging_cannot_replace_matching(self):
        # Reversing the effects on successive keys cancels the mean, not the spread.
        x = np.zeros((16, 2, 5))
        x[15, 0] = 0.4
        x[15, 1] = -0.4
        t = report.table(x)
        self.assertEqual(t["grouped"]["median"], [0.0] * 5)
        self.assertEqual(t["grouped"]["magnitude"], [0.4] * 5)
        self.assertEqual(t["above_grouped"], [2] * 3)
        self.assertEqual(t["above"], [[0] * 3] * 6)

    def test_incomplete_invalid(self):
        for v in ([1], [], [1, 2, 3], np.zeros(32), np.nan, [1, np.inf]):
            with self.assertRaises(ValueError):
                factorial.decompose(v)


class Selection(unittest.TestCase):
    @staticmethod
    def prior():
        return {
            "id": "demo",
            "v": 21,
            "request": {"near": 31},
            "parameters": {
                name: {"velocity_m_s": i % 2, "K": i, "pressure": i // 2, "tint": (i // 2) * 10}
                for i, name in enumerate(study.reference.FACTORS)
            },
            **{name: {"hash": str(i)} for i, name in study.ORIGINAL.items()},
        }

    def test_lookup(self):
        for v, h, c, t in itertools.product((0, 1), repeat=4):
            mask = v + 2 * h + 4 * c + 8 * t
            got = study.inputs(self.prior(), mask)
            self.assertEqual(got, {"velocity_m_s": v, "pressure": c, "K": h + 2 * c, "tint": 10 * t})
        for i in [-1, 0, 128, 1.5]:
            with self.assertRaises(ValueError):
                split.Arm(None, i, 34, 1)

    def test_trace_and_original(self):
        old = self.prior()
        out = {
            "id": "demo",
            "v": 21,
            "near": 31,
            "parameters": {name: study.inputs(old, i) for i, name in enumerate(split.LABELS)},
            **{name: {"hash": str(i)} for i, name in enumerate(split.LABELS)},
        }
        study.validate(out, old)
        out["m15"]["hash"] = "new"
        with self.assertRaises(ValueError):
            study.validate(out, old)
        out["m15"]["hash"] = "15"
        out["parameters"]["m01"]["K"] = 2
        with self.assertRaises(ValueError):
            study.validate(out, old)


if __name__ == "__main__":
    unittest.main()
