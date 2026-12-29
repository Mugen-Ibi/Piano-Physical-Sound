"""Sanity checks for R31q. Run in a separate process from unrelated benchmark harnesses."""
from collections import Counter
import unittest

import confirm as c
import guard
import layout


class Confirm(unittest.TestCase):
    def test_alias_in_full_reduction(self):
        case = c.cases.Case("chord", 48000, 64, 1, 300)
        row = dict(thread_id=0, cpu100=111, loop_ticks=10000, init_ticks=1,
                   hz=48000, msvc=15, empty=[(1, 1)] * c.stats.EMPTY)
        row.update({k: [0, 0, 0] for k in ("construction", "playback", "destruction")})
        row.update({k: [0]*4 for k in ("before", "ready", "done")})
        names = c.CONTROL, c.ALIAS
        data = {name: [(row, [(65 if j == i and i > 0 else 20, 500) for j in range(case.blocks)])]
                for i, name in enumerate(names)}
        out = guard.summary(case, data, names)
        self.assertEqual(out["misses_by_pair"], [[0, 1]])
        self.assertEqual(out["results"][c.ALIAS]["near_strike"], [1])
        self.assertEqual(out["results"][c.ALIAS]["remaining"], [0])

    def test_unique_relocation_mask(self):
        raw = b"abcd????tail"
        data = b"paddingabcd\x00\x11\x0a\x00tail"
        self.assertEqual(layout.locate(data, raw, [4]), 7)
        for wrong in (data + data, data[:-1]):
            with self.assertRaises(ValueError):
                layout.locate(wrong, raw, [4])

    def test_guard_schedule(self):
        jobs = list(guard.schedule())
        self.assertEqual(len(jobs), 160)
        self.assertEqual(Counter((j["condition"], j["other"]) for j in jobs),
                         {(i, n): 20 for i in range(4) for n in (c.CANDIDATE, c.ALIAS)})
        for a, b in zip(jobs[::2], jobs[1::2], strict=True):
            self.assertEqual(a, {**b, "order": b["order"][::-1]})
        self.assertEqual([x.blocks for _, x in guard.workload()], [3072, 1536, 1056, 72])
        self.assertNotEqual(jobs, list(guard.schedule(seed=3143)))
        with self.assertRaises(ValueError):
            list(guard.schedule(n=5))

    def test_guard_counts(self):
        row = guard.deltas([(100, 105), (100, 91), (100, 97), (100, 100)])
        self.assertEqual(row, dict(lower=2, higher=1, quartile_pct=[-9., -1.5, 0.]))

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
