"""Adversarial replay cases for the crossing and pow substitution report."""

import unittest

import numpy as np
import report as r


class Replay(unittest.TestCase):
    def test_input_and_zero(self):
        z = np.zeros((32, 7), dtype="<u4")
        one = z.copy()
        one[18, 0] = 1 << 31
        data = r.input_delta(z, one)
        self.assertEqual(data["any"]["total"], 1)
        self.assertEqual(data["free"]["branch"][2], 1)
        self.assertEqual(data["free"]["rate"], [0, 0, 1, 0])
        self.assertEqual(data["free"]["abs"]["max"], 0)
        a = np.zeros((32, 18), dtype="<u4")
        b = a.copy()
        b[18, :2] = 1 << 31
        result = r.differences(a, b, z, one)
        self.assertEqual(result["force_bits"]["total"], 1)
        self.assertEqual(result["absolute_N"]["max"], 0)
        self.assertEqual(result["nonzero_abs"], 0)
        self.assertEqual(r.counts(a), r.counts(b))

    def test_first_difference(self):
        x = np.zeros((16, 7), dtype="<u4")
        a = np.zeros((16, 18), dtype="<u4")
        a[:, 2] = 3
        b = a.copy()
        b[1:4, 11] = 1
        b[2, 5] = 12
        b[4, 5] = 3
        b[4, 12] = 4
        b[5, 2] = 1
        b[7, 0] = 2
        stats = r.power(a, b, x)
        self.assertEqual(stats["stages"][0]["first_different"]["total"], 3)
        self.assertEqual(stats["stages"][1]["before_return_difference"]["total"], 2)
        self.assertEqual(stats["stages"][1]["first_different"]["total"], 0)
        self.assertEqual(stats["unchanged_calls_different_result"]["total"], 1)

    def test_intervention(self):
        trace = np.zeros((16, 18), dtype="<u4")
        checks = np.zeros((16, 6), dtype="<u4")
        checks[3, 0] = 2
        checks[4, 0] = 8
        with self.assertRaises(ValueError):
            r.intervention(checks, trace)
        checks[4, 2] = 1
        record = r.intervention(checks, trace)
        self.assertEqual(record["failed"]["total"], 2)
        self.assertEqual(record["result"], 1)
        self.assertEqual(record["argument"], 1)


if __name__ == "__main__":
    unittest.main()
