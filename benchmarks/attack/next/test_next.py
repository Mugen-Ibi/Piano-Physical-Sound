import unittest
from collections import Counter
from itertools import product

import pilot

import build


class Next(unittest.TestCase):
    def test_schedule(self):
        jobs = pilot.schedule()
        self.assertEqual(jobs, pilot.schedule())
        self.assertEqual(len(jobs), 576)
        counts = Counter((tuple(x["case"]), x["arm"], x["order"][0]) for x in jobs)
        expected = {
            (case, name, a): 4 for case, name in product(build.fb.cases(), pilot.ARMS) for a in ("base", name)
        }
        self.assertEqual(counts, expected)

    def test_exact_edits(self):
        originals = {
            k: build.variant.git("show", build.SOURCE + ":engine/" + k).decode()
            for k in (build.CONTACT, build.PATH)
        }
        for name in build.MODELS:
            patched = dict(originals)
            for edit in build.edits(name):
                patched[edit.path] = edit.apply(patched[edit.path])
            s = patched[build.PATH]
            self.assertEqual(s.count("predictPoint("), 3 if name in ("carry", "both") else 0)
            self.assertEqual(patched[build.CONTACT].count("firstSpring ="), int(name in ("first", "both")))
            self.assertNotEqual(build.r31.record_model(s), s)
        self.assertIn(b"namespace piano::reference {", build.compare_header())

    def test_window_order(self):
        def fake(us, cycles, transition, tail):
            sample = [1, 1, cycles, us, 2, 2, 2, 2, transition, 1, tail, 1, 5, 1]
            return {"hz": 1000000, "sha": "x", "raw": [[999999] * 14] + [sample] * 6}

        left, right = fake(99, 99, 50, 200), fake(89, 79, 55, 150)
        pairs = [(i, i < 4, left, right) for i in range(8)]
        rec = pilot.compare((88, 64, 1), "first", pairs)
        self.assertAlmostEqual(rec["changes"]["cycles"]["median"], -20.0)
        self.assertAlmostEqual(rec["changes"]["us"]["median"], -10.0)
        self.assertAlmostEqual(rec["changes"]["transition_cycles"]["median"], 10.0)
        self.assertAlmostEqual(rec["changes"]["tail_cycles"]["median"], -25.0)
        self.assertEqual(rec["baseline"]["late"], 8)
        self.assertFalse(rec["warning"])
        with self.assertRaisesRegex(ValueError, "Missing"):
            pilot.compare((88, 64, 1), "first", pairs[:-1])

    def test_decision_uses_all_cases(self):
        rows = []
        for arm in pilot.ARMS:
            for case in build.fb.cases():
                item = {
                    k: {"median": 0.0 if arm == "self" else -2.1, "first": [-2.0, -2.0]} for k in pilot.METRICS
                }
                if arm == "first" and case == (88, 192, 2):
                    item["tail_cycles"]["median"] = 3.0000001
                rows.append({"case": case, "arm": arm, "changes": item, "warning": False})
        checked = pilot.screen(rows)
        self.assertTrue(checked["both"]["numerical_screen"])
        self.assertFalse(checked["first"]["numerical_screen"])
        self.assertFalse(checked["self"]["numerical_screen"])


if __name__ == "__main__":
    unittest.main()
