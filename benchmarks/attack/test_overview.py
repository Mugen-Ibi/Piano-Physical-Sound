import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import capacity_overview as audit


def summary(alerts, seed=9):
    return {
        "cases": [],
        "inputs": [],
        "hz": 9,
        "msvc": 1,
        "pairs": 4,
        "seed": seed,
        "calls": 2,
        "records": [{"case": "test", "backend": "sse2", "other": t, "review": v} for t, v in alerts.items()],
    }


class Paired(unittest.TestCase):
    def test_confirmation(self):
        clean = summary({"self": []})
        self.assertEqual(audit.matrix(clean)["shared"], [])
        alert = summary({"self": ["p99"], "candidate": ["mean"]})
        again = summary({"self": ["p99"], "candidate": ["deadlines"]}, 109)
        change = audit.matrix(alert, again)
        self.assertEqual(change["shared"], [["test", "sse2", "self", "p99"]])
        self.assertEqual(len(change["shared_condition"]), 2)
        for args in ((clean, again), (alert,), (alert, alert)):
            with self.assertRaises(ValueError):
                audit.matrix(*args)

    def test_counts(self):
        def pair(x, y, start):
            return {
                "base": {"metrics": {"misses": x}},
                "other": {"metrics": {"misses": y}},
                "base_first": start,
            }

        cases = [pair(2, 3, True), pair(3, 1, False), pair(0, 2, False), pair(2, 2, True)]
        d = audit.deadlines(cases)
        self.assertEqual(d["worse"], 2)
        self.assertEqual(d["fewer"], 1)
        self.assertEqual(d["total"], 1)
        self.assertEqual(d["base_first"]["total"], 1)
        self.assertEqual(d["other_first"]["total"], 0)
        with self.assertRaises(ValueError):
            audit.deadlines(cases[:-1])

    def test_chronology(self):
        ok = [
            [2, "x", "avx2", "self"],
            [2, "x", "avx2", "parent"],
            [3, "x", "avx2", "parent"],
            [3, "x", "avx2", "self"],
        ]
        self.assertEqual(audit.ordered(ok)["data"], ok)
        with self.assertRaises(ValueError):
            audit.ordered(ok[:2] + list(reversed(ok[2:])))
        with self.assertRaises(ValueError):
            audit.ordered(ok + [ok[0]])

    def test_right_tail(self):
        trials = [[20, 1, 5] + [1] * 12, [20, 0, 0] + [2] * 12, [20, 2, 10] + [50] * 12]
        r = audit.across(trials)
        self.assertEqual((r["misses"], r["calls"], r["miss_pct"]), (3, 60, 5))
        self.assertEqual((r["median"]["max_us"], r["max_us"]), (2, 50))
        self.assertEqual(r["max_cycles"], 50)
