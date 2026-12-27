"""Test exact comparison boundaries and complete paired scheduling."""

import unittest
from collections import Counter
from fractions import Fraction

import trial


def sample(cycles, tick, later=100):
    values = [1] * (2 * len(trial.fb.METRICS))
    values[0], values[1], values[8], values[10] = cycles - 1, tick - 1, later, later
    return values


def launches(delta, late=0):
    results = []
    for i in range(8):
        a = {"raw": [sample(300, 21_000)] + [sample(100, 200)] * 6, "hz": 10_000_000}
        b = {"raw": [sample(300, 21_000)] + [sample(100 + delta, 200, 100 + late)] * 6, "hz": 10_000_000}
        results.append((i, i % 2 == 0, a, b))
    return results


def ensemble(over=3):
    return [trial.contrast(c, "first", launches(-2, over)) for c in trial.fb.cases()]


class Cost(unittest.TestCase):
    def test_schedule(self):
        rows = trial.schedule()
        self.assertEqual(len(rows), 720)
        self.assertEqual(rows, trial.schedule())
        self.assertEqual(len({(tuple(row), arm, i) for row, arm, i, _ in rows}), 720)
        counts = Counter((tuple(case), arm, tuple(order)) for case, arm, _, order in rows)
        self.assertEqual(set(counts.values()), {4})
        self.assertEqual(len(counts), 180)
        self.assertEqual(trial.subject("self"), "base")

    def test_rank(self):
        rows = ensemble()
        cells = trial.filter_arm(rows, 0)
        self.assertTrue(cells["screen"])
        self.assertEqual(cells["main_median"], -2)
        self.assertIsInstance(cells["main_median"], Fraction)
        self.assertEqual(cells["worst"]["tail_cycles"], 3)
        self.assertEqual(cells["windows"]["main"]["calls"], 672)
        self.assertEqual(cells["windows"]["main"]["base_misses"], 96)
        self.assertEqual(cells["windows"]["shift"]["base_misses"], 48)
        self.assertFalse(trial.filter_arm(rows, -2)["screen"])
        self.assertFalse(trial.filter_arm(ensemble(4), 0)["screen"])
        for i in range(3):
            rows[i] = trial.contrast(tuple(rows[i]["case"]), "first", launches(0))
            self.assertEqual(trial.filter_arm(rows, 0)["screen"], i < 2)

    def test_median(self):
        data = launches(-2)[0][2]
        data["raw"][-3:] = [sample(101, 201)] * 3
        result = trial.launch(data)
        self.assertEqual(result["cycles"], Fraction(201, 2))
        self.assertEqual(result["ticks"], Fraction(401, 2))

    def test_unbalanced(self):
        case = next(iter(trial.fb.cases()))
        half = launches(0)[:4]
        for invalid in (half, half + half, [(i, True, a, b) for i, _, a, b in launches(0)]):
            with self.assertRaises(ValueError):
                trial.contrast(case, "first", invalid)


if __name__ == "__main__":
    unittest.main()
