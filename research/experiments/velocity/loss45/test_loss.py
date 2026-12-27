"""R45d analytic, phase, endpoint and selection controls, independent of the recordings."""

from __future__ import annotations

import unittest

import numpy as np

from . import measure as m
from . import models
from . import report as r


class Checks(unittest.TestCase):
    def test_analytic_power(self):
        # No factor of two from a one-sided FFT enters this modal calculation.
        for hz in (44100, 48000, 88200, 96000):
            n = np.arange(1, 3 * hz + 1)
            for f in (1327, 2111, 3041):
                u = 1 - np.cos(4 * np.pi * f / hz)
                for loss in (2.7 + 0.00035 * f, np.pi * f * 0.02):
                    q = np.exp(-2 * loss / hz)
                    closed = q * (1 + q) * u / (2 * (1 - q) * ((1 - q) ** 2 + 2 * q * u))
                    direct = np.sum((np.exp(-loss * n / hz) * np.sin(2 * np.pi * f * n / hz)) ** 2)
                    self.assertLess(abs(closed / direct - 1), 2e-8)

    def test_arm_boundaries(self):
        self.assertEqual(len(models.edits("control")), 0)
        for arm in models.NAMES[1:]:
            (edit,) = models.edits(arm)
            self.assertEqual(edit.path, "physics/returns.h")
            self.assertIn("5.45f + .017f * f", edit.after)
        with self.assertRaises(ValueError):
            models.edits("tail")

    def test_line_definition(self):
        z = {
            "lines": [
                {"hz": 2108, "phase": -60},
                {"hz": 2113, "phase": 60},
                {"hz": 2457, "phase": 60.1},
                {"hz": 3045, "phase": 0},
            ]
        }
        self.assertEqual(m.targets(z), [True, False, False])

    def test_deadband(self):
        def decisions(delta, n):
            cell = {}
            for name in r.NAMES:
                changes = [0.0] * len(r.FIELDS)
                if name != "control":
                    changes[0] = delta
                med = [0.0] * len(changes)
                if name != "control":
                    med[r.FIELDS.index("concentration")] = -3.0
                cell[name] = {
                    "error": {"delta": changes},
                    "weak": {"targets": 70 if name == "control" else n, "med": med},
                }
            peaks = {k: {"over": 0} for k in r.NAMES}
            return r.flags({"common": {"b1": {"spans": {"bass": cell, "all": cell}}}}, peaks)["continue"]

        self.assertEqual(decisions(0.1, 35)["span_holds"], [])
        self.assertTrue(decisions(0.1, 35)["target"]["common"]["response"])
        self.assertEqual(len(decisions(0.5, 36)["span_holds"]), 1)
        self.assertEqual(len(decisions(0.501, 36)["span_holds"]), 2)
        self.assertFalse(decisions(0.1, 36)["target"]["common"]["response"])

    def test_pedal_pairing(self):
        rows = [
            {"v": v, "dyn": d, "ped": p, "key": k}
            for k in (22, 66)
            for v, d, p in [(24, "P", 0), (105, "F", int(k == 66))]
        ]
        pairs = r.contrasts.pairs(rows, "P", "F")
        self.assertEqual([(hi["key"], lo["key"]) for hi, lo in pairs], [(22, 22)])


if __name__ == "__main__":
    unittest.main()
