"""A10f/g. Check the subset, A10d reuse and split point accounting."""

import unittest
from collections import Counter

import numpy as np

from research.experiments.receiver import isolate, models, prelude


class TestReceiver(unittest.TestCase):
    def test_design_and_negative_controls(self):
        self.assertEqual(len(set(isolate.GRID)), 1152)
        for index in range(6):
            counts = Counter(g[index] for g in isolate.GRID)
            self.assertEqual(len(set(counts.values())), 1)
        self.assertEqual(sum(g[2] != 89 and g[-1] == "5e-13" for g in isolate.GRID), 216)
        self.assertEqual(sum(g[2] == 89 for g in isolate.GRID), 288)

    def test_comparison_intervals(self):
        rows = np.zeros((3, 130), dtype=np.float32)
        rows[0, 101] = -0.0
        rows[2, 101] = 2.0
        rows[2, 102] = 3.0
        rows[2, 128] = 4.0
        self.assertEqual(
            isolate.compare(rows, 51),
            {"future": (1, 0.0), "prefix": (1, 2.0), "suffix": (1, 3.0), "final": (1, 4.0)},
        )
        rows[0, 0] = np.nan
        with self.assertRaises(ValueError):
            isolate.compare(rows, 1)

    def test_versions(self):
        direct = models.direct()
        self.assertEqual({e.path for e in direct}, {"physics/passive.cpp", "physics/passive.h", models.BANK})
        self.assertEqual(models.edits("direct24")[:-1], direct)
        self.assertEqual(models.edits("direct36"), direct)
        self.assertEqual(models.edits("rest"), models.idle(False))
        self.assertEqual(models.edits("clock"), direct + models.idle(True))
        self.assertFalse(any("receivers.phase" in e.after for e in models.edits("rest")))
        self.assertEqual(sum("receivers.phase" in e.after for e in models.edits("clock")), 1)
        with self.assertRaises(ValueError):
            models.edits("missing")

    def test_preludes(self):
        for rate in prelude.RATES:
            jobs = prelude.jobs(rate)
            self.assertEqual(len(jobs), 9)
            for length, actions in jobs.values():
                self.assertTrue(all(0 <= e.frame < length for e in actions))
                self.assertEqual(actions, sorted(actions, key=lambda e: e.frame))
            self.assertEqual(sum(n <= 2049 for n, _ in jobs.values()), 4)


if __name__ == "__main__":
    unittest.main()
