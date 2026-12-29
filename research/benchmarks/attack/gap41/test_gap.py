from __future__ import annotations

import unittest

import numpy as np

from . import observe as o
from . import report as r


class TestGap(unittest.TestCase):
    def test_inputs(self):
        cases = list(o.cases())
        self.assertEqual(len(cases), 51)
        self.assertEqual(len({k for k, _ in cases}), 51)
        self.assertEqual(len({v for _, v in cases}), 51)
        self.assertEqual(sum(v[2] == 0 for _, v in cases), 9)
        self.assertEqual(dict(cases)["k53-n125-g100"], (53, 125, 100))
        self.assertEqual(dict(cases)["k53-n92-g100"], (53, 92, 100))
        self.assertIn("gap41End", o.driver()["contract.cpp"])
        self.assertIn("rows[i][k]", o.driver()["contract.cpp"])

    def test_zero_scale(self):
        self.assertIsNone(r.change(0, 1))
        self.assertIsNone(r.change(1, 0))
        self.assertEqual(r.change(1, 100), 20)
        z = np.zeros(257)
        q = r.compare(z, z)
        self.assertEqual(q["error"], 0.0)
        self.assertIsNone(q["relative"])
        self.assertIsNone(r.describe(z)["first"])
        self.assertIsNone(r.compare(z[:0], z[:0])["max"])
        self.assertIsNone(r.effect(q, q)["normalized_delta_db"])

    def test_strength_control(self):
        x = np.zeros(257, np.float32)
        x[0] = 2.0
        x[256] = 1.0
        y = x[::-1]
        d = r.effect(r.compare(x, y), r.compare(2 * x, 2 * y))
        self.assertEqual(d["trial"]["error"], 8.0)
        self.assertEqual(d["normalized_delta_db"], 0.0)
        self.assertAlmostEqual(d["delta_db"], 6.020599913, places=8)
        s = r.describe(x)
        self.assertEqual((s["first"], s["last"], s["contact"]), (0, 256, 2))
        self.assertAlmostEqual(s["ms_N2"], 5.0 / 257)
        self.assertAlmostEqual(s["impulse_Ns"], 3.0 / 48000)
        for bad in (-x, np.full(257, np.nan), x[:-1]):
            with self.assertRaises(ValueError):
                r.describe(bad)

    def test_shift(self):
        base = np.zeros(o.CHANNELS, np.float32)
        base[:, : o.ACTIVE, :, 13].view("<u4")[:] = 1
        base[:, : o.ACTIVE : 257, :, 9] = 2.0
        base[:, : o.ACTIVE : 257, :, 8] = 1.0e-3
        base[:, : o.ACTIVE : 257, :, 3] = 1.0 / 48000
        spec = (53, 125, 100)
        idx = o.KEYS.index(53)
        t = 124 * 257
        o.validate(base, base, (53, 0, 0))
        changed = base.copy()
        gap = np.float32(100) * np.float32(1.0e-6)
        changed[:, t, idx, 1] = -gap
        changed[:, t, idx, 8] -= gap
        o.validate(changed, base, spec)
        for at, k, col in (
            (t - 1, idx, 7),
            (t, idx, 1),
            (t, idx, 8),
            (t, idx, 9),
            (t, idx + 1, 7),
            (t + 257, idx, 1),
            (t + 257, idx, 4),
            (t + 10, idx, 13),
        ):
            x = changed.copy()
            x[1, at, k, col] = np.float32(9.0)
            with self.assertRaises(ValueError):
                o.validate(x, base, spec)
        x = base.copy()
        x[1, t, idx, 1] = -0.0
        with self.assertRaises(ValueError):
            o.validate(x, base, (53, 125, 0))


if __name__ == "__main__":
    unittest.main()
