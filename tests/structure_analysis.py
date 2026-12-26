"""Energy, grouping and reference checks for low structural modes."""
import math
import unittest

import numpy as np

from research.experiments import structure, structure_metrics


class StructureTests(unittest.TestCase):
    def test_carrier_matches_time_integration(self):
        for hz, rate in zip(structure.HZ, structure.RATES, strict=True):
            for a in (rate, rate*.46):
                t = np.arange(0, 6, 1/24000.)
                x = np.sin(2*math.pi*hz*t)*np.exp(-a*t)*(-np.expm1(-31*t))
                self.assertAlmostEqual(float(np.sum(x*x)/24000), structure.energy(a, hz), places=11)

    def test_envelope_preserved_but_carrier_not_exact(self):
        for mode in structure.bed_check(structure.CHOICES["flash"]):
            self.assertAlmostEqual(mode["envelope_db"], 0., places=12)
            self.assertGreater(abs(mode["impulse_db"]), 0.)
            self.assertLess(abs(mode["impulse_db"]), .01)
        self.assertGreater(max(abs(mode["envelope_db"]) for mode in
                               structure.bed_check(structure.CHOICES["wood"])), .1)

    def test_energy_domain(self):
        for bad in (-1., 0., math.inf, math.nan):
            with self.assertRaises(ValueError):
                structure.energy(bad)
            with self.assertRaises(ValueError):
                structure.energy(8., bad)

    def test_ports_held_separate(self):
        self.assertEqual(set(structure.CHOICES), {"base"} | set(structure_metrics.LOCKED))
        self.assertFalse(structure.edits("base"))
        for name in structure_metrics.LOCKED:
            changes = structure.edits(name)
            self.assertEqual([c.path for c in changes], [structure.HEADER]*len(changes))
            self.assertEqual(len(changes), 1 + int(name in ("flash", "wood")))
            body = "\n".join((structure.FRAME, structure.BED))
            for edit in changes:
                body = edit.apply(body)
            self.assertIn("137.f", body)
            self.assertEqual("power(loss)" in body, name == "flash")

    def test_signed_pedal_delta(self):
        self.assertEqual(structure_metrics.residual([1, 3], [33, 35]), [32, 32, 0])
        self.assertEqual(structure_metrics.residual([1, 3], [4, 5]), [3, 2, -1])
        self.assertEqual(structure_metrics.abs_mean([[-3, 1, 4], [1, 3, 2]]), [2, 2, 3])


if __name__ == "__main__":
    unittest.main()
