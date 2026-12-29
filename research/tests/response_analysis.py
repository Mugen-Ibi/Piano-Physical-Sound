"""R42. Development-only checks, with synthetic levels and packet streams."""

import unittest
from itertools import product

import numpy as np

from research.experiments.velocity.response import curves, probe, report, study
from research.framework.native import Event


def make_levels(slope):
    return [
        {
            "set": "b1",
            "key": k,
            "v": v,
            "real": {"level": slope * (v - 56) - 72.0 + k},
            "B": {"level": v - 56 - 24.0 - k},
        }
        for k, v in product(curves.KEYS, curves.STEPS)
    ]


class Calibration(unittest.TestCase):
    def test_no_shared_block(self):
        for k in curves.KEYS:
            near = curves.training("b1", k, "near")
            all_other = curves.training("b1", k, "global")
            self.assertEqual(len(near), 22)
            self.assertEqual(len(all_other), 77)
            self.assertTrue(set(near).issubset(all_other))
            self.assertTrue(all((i - 21) // 11 != (k - 21) // 11 for i in all_other))
            self.assertEqual(curves.training("b1", k, "self"), (k,))
            self.assertIn(k, curves.training("maps", k, "near"))
            self.assertEqual(curves.training("maps", k, "global"), curves.KEYS)
        with self.assertRaises(ValueError):
            curves.training("maps", 60, "self")

    def test_null_and_gain_invariance(self):
        rows = make_levels(1.0)
        rows.append({"set": "maps", "key": 49, "v": 21, "real": {"level": float("nan")}})
        levels = curves.contrasts(rows)
        q = curves.solve(levels, curves.KEYS)
        self.assertEqual(q["command"], list(range(1, 128)))
        self.assertEqual(q["ties"] + q["low"] + q["high"], 0)

    def test_rounding_and_clamping(self):
        data = curves.tables(make_levels(0.5))
        values = data["b1"]["near"]["61"]
        self.assertEqual(values["command"][11], 34)
        self.assertEqual(values["command"][55], 56)
        # Half-way points round to even, preserving order.
        self.assertEqual(values["command"][56:59], [56, 57, 58])
        self.assertEqual(
            curves.requested(data, {"key": 60, "v": 111, "set": "maps"}), {"near": 84, "global": 84}
        )
        self.assertGreater(values["ties"], 0)
        over = curves.solve(curves.contrasts(make_levels(2.0)), (21,))
        self.assertEqual((over["low"], over["high"]), (2, 3))
        self.assertEqual(over["knots"][1], 12)
        self.assertEqual(over["knots"][-2], 111)

    def test_reject_repeat_missing_and_reversal(self):
        rows = make_levels(1)
        for incomplete in (rows[:-1], rows + rows[-1:]):
            with self.assertRaises(ValueError):
                curves.contrasts(incomplete)
        rows[1]["B"]["level"] = rows[0]["B"]["level"]
        with self.assertRaises(ValueError):
            curves.contrasts(rows)

    def test_assigned_only(self):
        class FakeBank:
            def instance(self):
                return self

            def process_into(self, out, events):
                self.result = events

        bank = FakeBank()
        cmd = probe.SetCommand(bank, 90, 77).instance()
        original = [Event.cc(0, 64, 127), Event.on(14, 66, 90), Event.on(32, 66, 0), Event.off(35, 66)]
        cmd.process_into(None, original)
        self.assertEqual(bank.result, [original[0], Event.on(14, 66, 77), *original[2:]])
        self.assertEqual(original[1].value, 90)
        with self.assertRaises(ValueError):
            cmd.process_into(None, [Event.on(0, 64, 33)])

    def test_nonadditivity_is_within_pair(self):
        def row(levels):
            return {
                label: {
                    "level": v,
                    "bright": 0.0,
                    "center": 0.0,
                    "attack": 0.5 * v,
                    "late": v + 2,
                    "alt": v,
                    "altBright": 0.0,
                }
                for label, v in zip(("real", *study.USUAL), levels, strict=True)
            }

        upper = row([1, 2, 3, 4, 6, 7])
        lower = row([0] * 6)
        detail = report.response([(upper, lower)], study.USUAL)
        self.assertEqual(detail["interaction"][0], 1.0)
        self.assertEqual(detail["interaction"][4], 1.5)
        self.assertEqual(detail["absolute"][0][5], 0.0)
        np.testing.assert_array_equal(np.array(detail["signed"])[:, 0], np.array([1.0, 2.0, 3.0, 5.0, 6.0]))


if __name__ == "__main__":
    unittest.main()
