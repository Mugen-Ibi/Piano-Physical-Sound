"""Sanity checks for R31q. Run in a separate process from unrelated benchmark harnesses."""
from collections import Counter
import unittest

import confirm as c


class Confirm(unittest.TestCase):
    def test_trials_match_plan(self):
        for group, total in (("cold", 288), ("repeat", 4)):
            s = list(c.schedule(group))
            self.assertEqual(s, list(c.schedule(group)))
            self.assertEqual(len(s), total)
            for a, b in zip(s[::2], s[1::2], strict=True):
                self.assertEqual(a, {**b, "order": b["order"][::-1]})
                self.assertCountEqual([c.CONTROL, a["other"]], a["order"])
        counts = Counter((r["backend"], r["other"]) for r in c.schedule("cold"))
        self.assertEqual(counts, {("avx2", c.CANDIDATE): 96, ("sse2", c.CANDIDATE): 96,
                                  ("avx2", c.ALIAS): 96})

    def test_same_trigger_different_shift(self):
        cold, seq = c.stimulus("cold")
        self.assertEqual(seq, [(0, 1, 21 + (37 * k) % 88, 82) for k in range(64)])
        self.assertEqual(cold.frames, 6144)
        self.assertEqual([(lo * 64, hi * 64) for lo, hi in c.SEGMENTS.values()],
                         [(0, 64), (64, 1152), (1152, 4992), (4992, 6144)])
        repeat, events = c.stimulus("repeat")
        self.assertEqual(repeat.blocks, 90000)
        self.assertEqual(events, [(x + 127, *e) for x, *e in c.cases.events(repeat, [])])

    def test_cross_tab_and_deadline(self):
        def data(first):
            return [[(t, 100), (1000, 150)] for t in first]
        # At hz=960000, 640 ticks is inside the 64-frame budget.
        a = data([640, 650, 600, 712])
        b = data([560, 630, 770, 791])
        row = c.paired_period(a, b, 0, 1, 960000)
        self.assertEqual(row["miss_cross"], [1, 1, 1, 1])
        self.assertEqual(row["base"]["misses"], [0, 1, 0, 1])
        self.assertEqual(row["other"]["misses"], [0, 0, 1, 1])
        self.assertEqual(row["delta_cycles"], [0, 0, 0])
        row = c.paired_period(a, b, 0, 2, 960000)
        self.assertEqual(row["miss_cross"], [0, 0, 0, 4])
        self.assertEqual(row["base"]["calls"][:2], [8, 6])
        self.assertEqual(row["other"]["total_cycles"], [250] * 6)


if __name__ == "__main__":
    unittest.main()
