import unittest

import numpy as np
from prelude_pairs import summarize, tally


class Pairs(unittest.TestCase):
    def setUp(self):
        self.x = np.array([[[10, 60, 0], [10, 50, 1], [12, 55, 0]]] * 4)
        self.y = self.x.copy()
        self.y[0, 0] = [12, 50, 0]
        self.y[:2, 1, 0] = 11
        self.y[:3, 2, 0] = 8

    def test_boundary(self):
        result = summarize([tally(self.x, self.y, 10, 100, 100)])
        self.assertEqual(result["misses"], [4, 4])
        self.assertEqual(result["both"], 1)
        self.assertEqual(result["left"]["repetitions"], [2, 0, 0, 1, 0])
        self.assertEqual(result["right"]["repetitions"], [1, 1, 1, 0, 0])
        self.assertEqual(result["right"]["event"], 2)
        self.assertEqual(result["right"]["longer_but_fewer_cycles"], 1)
        self.assertEqual(result["change_by_round"], [1, 0, -1, 0])

    def test_unchanged(self):
        result = summarize([tally(self.x, self.x, 10, 100, 100)])
        self.assertEqual(result["net_by_index"][4], 3)
        self.assertIsNone(result["left"]["median_percent"])

    def test_mismatched_input(self):
        self.y[0, 2, 2] += 1
        with self.assertRaises(ValueError):
            tally(self.x, self.y, 10, 100, 100)


if __name__ == "__main__":
    unittest.main()
