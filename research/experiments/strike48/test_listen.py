import random
import unittest
from collections import Counter, defaultdict

from . import listen


class Sessions(unittest.TestCase):
    def test_schedule(self):
        for seed in range(32):
            timeline = listen.order(list(range(24)), random.Random(seed))
            counts = defaultdict(list)
            for group in timeline.values():
                self.assertEqual(12, len({k for k, _, _ in group}))
                self.assertEqual(
                    Counter({(t, ans): 3 for t in ("first", "last") for ans in "AB"}),
                    Counter((t, a) for k, t, a in group),
                )
                for k, t, a in group:
                    counts[k].append((t, a))
            for k in range(24):
                self.assertEqual({t for t, a in counts[k]}, {"first", "last"})
                self.assertEqual({a for t, a in counts[k]}, {"A", "B"})

    def test_missing(self):
        with self.assertRaises(ValueError):
            listen.order([1] * 24, random.Random(3))
