import unittest

import locations as loc


class TestLocations(unittest.TestCase):
    def test_cross_order_boundary_and_budget(self):
        case = loc.q.cases.Case("repeat", 64000, 64, 88, 4)
        a = [(t, 30) for t in (1, 2, 1, 3)]
        b = [(t, 50) for t in (1, 1, 2, 3)]
        table = loc.cross(case, 1000, ["first"] * 4, [0, 0, 1, 1], a, b)
        self.assertEqual(table["first"], [1, 1, 0, 0, 3, 2, 60, 100])
        self.assertEqual(table["first_edge"], [0, 0, 1, 1, 4, 5, 60, 100])
        self.assertEqual(loc.account(table), [2, 2])
        self.assertEqual(loc.collapse(table)["first"], [1, 1, 1, 1, 7, 7, 120, 200])
        self.assertEqual(loc.pooled([table, table])["first"], [2, 2, 0, 0, 6, 4, 120, 200])
        with self.assertRaises(ValueError):
            loc.cross(case, 1000, ["first"] * 4, [0, 0, 1, 1], a, b[:-1])

    def test_long_input_positions(self):
        for name, case in loc.q.profiles("long").items():
            labels, boundary = loc.classify(case, loc.q.events(name, case))
            self.assertEqual(len(labels), 90000)
            self.assertEqual(labels.index("first"), 1 if name == "repeat127" else 0)
            self.assertEqual(labels.count("strike"), 119)
            self.assertEqual(sum(boundary), 5625)
            for role in ("post1", "post2", "post3", "post4", "release"):
                self.assertEqual(labels.count(role), 120)
            self.assertEqual(labels.count("post5_15"), 120 * 11)
            self.assertEqual(labels.count("other"), 90000 - 120 * 17)


if __name__ == "__main__":
    unittest.main()
