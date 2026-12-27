"""Distinguish sign-only changes from nonzero values and clock drift."""

import unittest

import numpy as np

from .check import PHASE, ROW, SIGN, compare


class ComparisonTest(unittest.TestCase):
    def test_word_types(self):
        a = np.zeros((2, 3, ROW), dtype="<u4")
        b = a.copy()
        a[0, 0, 0] = SIGN
        b[0, 0, 1] = SIGN
        a[1, 1, 0] = SIGN | 1
        b[1, 1, 0] = 1
        a[0, 1, 0] = 1
        a[1, 2, PHASE] = 1
        a[:, :, PHASE + 1:] = 1
        self.assertEqual(compare(a, b), dict(cases=[1, 2, 0], words=[2, 2, 0],
                                             numeric=[0, 2, 0], phase=[0, 0, 1]))

    def test_reject_truncated_row(self):
        row = np.zeros((1, 2, ROW - 1), dtype="<u4")
        with self.assertRaises(ValueError):
            compare(row, row)


if __name__ == "__main__":
    unittest.main()
