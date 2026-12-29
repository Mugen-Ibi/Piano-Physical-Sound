"""Work and force cross-checks for R38a."""

import unittest

import numpy as np

from research.experiments.coupled import analyze as a, trial


class CoupledAudit(unittest.TestCase):
    def test_full_factorial_then_matched_subset(self):
        keys = list(trial.grid())
        self.assertEqual(len(set(keys)), len(keys))
        self.assertEqual(len(keys), 3432)
        self.assertEqual(len(trial.LABELS), 8)
        main = set(k[1:] for k in keys if k[0] == 44100)
        self.assertEqual(len(main), 3168)
        for rate in trial.RATES[1:]:
            tiny = set(k[1:] for k in keys if k[0] == rate)
            self.assertEqual(len(tiny), 66)
            self.assertTrue(tiny < main)

    def test_alignment_uses_impulse(self):
        y = np.array([1.0, 2.0, 4.0, 2.0, 6.0, 0.0])
        self.assertAlmostEqual(a.averaged_difference(np.array([1.5, 3.0, 3.0]), 0.02, y, 0.01), 0.0)
        self.assertAlmostEqual(a.averaged_difference(np.array([1.5, 3.0]), 0.02, y, 0.01), 6.0 / 15.0)
        self.assertAlmostEqual(a.averaged_difference(np.array([1.5, 3.0, 3.0, 4.0]), 0.02, y, 0.01), 8.0 / 15.0)
        self.assertAlmostEqual(a.averaged_difference(np.array([3.0, 0.0]), 0.01, np.array([0.0, 3.0]), 0.01), 2.0)

    def test_budget_is_per_subsystem(self):
        r = {k: 0.0 for k in (*a.FIELDS, *a.IDENTITY)}
        r.update(frames=100, felt_error=9.0e-9, wire_error=1.1e-8)
        s = a.summarize([r, dict(r, wire_error=0.0)])
        self.assertEqual(s["failed"], 1)
        self.assertEqual(s["violations"]["wire_error"], 1)
        self.assertEqual(s["violations"]["felt_error"], 0)
        self.assertEqual(s["violations"]["step"], 0)

    def test_force_file_must_close_momentum_and_energy(self):
        f = np.zeros(1200)
        f[2:4] = 12.0
        dt = float(np.float32(1 / 48000))
        mass = 24.0 * dt
        r = dict(
            frames=1200,
            dt=dt,
            first=2,
            last=3,
            count=2,
            contacts=1,
            force=12.0,
            limited=0,
            min_cs=1.0e-9,
            max_cs=2.0e-9,
            iterations=3,
            impulse=mass,
            mass=mass,
            speed=1.0,
            bounce=0.0,
            initial=0.5 * mass,
            wire_work=0.5,
            felt_work=0.5,
            hammer_work=1.0,
            wire=0.4,
            potential=0.1,
            total=0.5,
        )
        a.validate(r, f)
        for field in ("contacts", "bounce", "potential", "hammer_work", "count", "force", "initial"):
            with self.assertRaises(ValueError):
                a.validate(dict(r, **{field: r[field] + 0.1}), f)


if __name__ == "__main__":
    unittest.main()
