"""Check published values by direct Decimal power and monotone sign tests."""

import json
import struct
import unittest
from decimal import Decimal as D, localcontext

from audit import OUTPUT, first
from reference import rounding


def decode(hexadecimal):
    return D(struct.unpack(">f", bytes.fromhex(hexadecimal))[0])


def raw(args, force):
    free, start, compliance, dt, stiffness, power, hysteresis = args
    end = free - compliance * force
    speed = (end - start) / dt
    depth = max(D(0), (start + end) / 2) * 1000
    multiplier = max(decode("3e3851ec"), min(decode("3ff33333"), 1 + hysteresis * speed))
    return (depth ** power) * (multiplier * stiffness) - force


class Checks(unittest.TestCase):
    def test_requires_common_prefix(self):
        a = (0, 0, 1, 0, 12, 0, 0, 0, 0, 0, 0, 20)
        self.assertIsNone(first(a, a))
        self.assertEqual(first(a, a[:-1] + (21,)), 0)
        with self.assertRaises(ValueError):
            first(a, a[:4] + (13,) + a[5:])
        with self.assertRaises(ValueError):
            first(a, (1,) + a[1:])

    def test_ambiguous_midpoint_fails_closed(self):
        with localcontext() as ctx:
            ctx.prec = 64
            with self.assertRaisesRegex(ValueError, "ambiguous rounding"):
                rounding(1 + D(2) ** -24, D(1), [0x3f800000, 0x3f800001])

    def test_all_saved_values(self):
        lines = (OUTPUT / "rows.jsonl").read_bytes().splitlines()
        self.assertEqual(len(lines), 1510)
        seen = set()
        with localcontext() as ctx:
            ctx.prec = 82
            for line in lines:
                row = json.loads(line)
                with self.subTest(index=row["index"]):
                    self.assertNotIn(row["index"], seen)
                    seen.add(row["index"])
                    self.check_row(row)

    def check_row(self, row):
        args = list(map(decode, row["inputs"]))
        y = decode(row["base"]) ** args[5]
        outputs = list(map(decode, row["returns"]))
        lo, hi = sorted(outputs)
        self.assertEqual(abs(int(row["returns"][0], 16) - int(row["returns"][1], 16)), 1)
        self.assertTrue(lo < y < hi)
        self.assertEqual(decode(row["nearest"]), min(outputs, key=lambda u: abs(y - u)))
        self.assertEqual(D(row["midpoint_ulp"]), D(format(abs((hi + lo) / 2 - y) / (hi - lo), ".17E")))
        target = D(row["target_N"])
        if row["saturated"]:
            self.assertEqual(target, 950)
            self.assertGreaterEqual(raw(args, target), 0)
        else:
            # Verify the final decimal place directly, without Newton or a derivative.
            radius = D(5).scaleb(target.as_tuple().exponent - 1)
            self.assertGreater(raw(args, target - radius), 0)
            self.assertLess(raw(args, target + radius), 0)
        for i, force in enumerate(map(decode, row["loads"])):
            residual = raw(args, force)
            for key, result in (("power_ulp", (outputs[i] - y) / (hi - lo)),
                                ("raw_N", residual), ("projected_N", min(950 - force, residual))):
                self.assertEqual(D(row[key][i]), D(format(result, ".17E")))
            error = D(row["force_error_N"][i])
            if row["saturated"]:
                self.assertEqual(error, D(format(force - 950, ".17E")))
            else:
                radius = D(5).scaleb(error.as_tuple().exponent - 1)
                self.assertGreater(raw(args, force - error - radius), 0)
                self.assertLess(raw(args, force - error + radius), 0)
        # This equality is an observation about these data, not a general identity.
        self.assertEqual(row["raw_N_closer"], row["force_error_N_closer"])
        self.assertEqual(row["projected_N_closer"], row["force_error_N_closer"])


if __name__ == "__main__":
    unittest.main()
