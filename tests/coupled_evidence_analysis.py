"""Small, source-free negative controls for the R38e-g archive."""

import copy
import unittest

from research.experiments.coupled import evidence


class Copies(unittest.TestCase):
    def setUp(self):
        outputs = {f"probe_{w}": {"files": {f"{w}.csv": "rows", f"{w}.f64": "force"}} for w in ("sse2", "avx2")}
        self.native = {"result": {"outputs": outputs}}
        self.record = {
            "native": copy.deepcopy(self.native),
            "widths": {"sse2": {"failed": 11}, "avx2": {"failed": 11}},
        }

    def verify(self):
        return evidence.verified_widths(self.record, self.native, "native")

    def test_preserve_negative(self):
        old = copy.deepcopy(self.record)
        saved = self.verify()
        self.assertEqual(saved["common"]["failed"], 11)
        self.assertEqual(saved["traces"], self.native)
        self.assertEqual(old, self.record)

    def test_lost_or_changed_width(self):
        self.record["widths"]["sse2"]["failed"] = 0
        with self.assertRaises(ValueError):
            self.verify()
        del self.record["widths"]["sse2"]
        with self.assertRaises(ValueError):
            self.verify()

    def test_trace_has_priority_over_aggregate(self):
        self.native["result"]["outputs"]["probe_sse2"]["files"]["sse2.f64"] = "different"
        with self.assertRaises(ValueError):
            self.verify()
        self.record["native"] = copy.deepcopy(self.native)
        with self.assertRaises(ValueError):
            self.verify()


if __name__ == "__main__":
    unittest.main()
