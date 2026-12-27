"""R38c. Cross-check stored limits, impulse and retirement diagnostics."""
import unittest

import numpy as np

from research.experiments.coupled.instrument import capture, measure, variants


def row():
    r = {k: 0. for k in measure.FIELDS}
    r.update({k + "_at": -1 for k in measure.GATES if k != "limited"})
    r.update(dict(rate=44100, key=61, vel=83, soft=0, bright=1, frames=4, dt=.1, speed=1.,
                  mass=1., K=20., power=2., alpha=.1, initial=.5, force=5., impulse=1.,
                  first=0, last=1, contacts=1, active=3, iterations=3, min_cs=1.e-5, wire_work=1.))
    return r


class Instrument(unittest.TestCase):
    def test_synthetic_work(self):
        base = row()
        f = np.array([5., 5., 0., 0.])
        observed = measure.compare(base, f, base, f)
        self.assertTrue(measure.summarize([observed])["diagnostics"])
        self.assertEqual(measure.summarize([observed])["failed"], 0)
        # A good force history alone must not hide numerical failures.
        changed = dict(observed, dx=2.e-12, dx_at=1)
        stats = measure.summarize([changed])
        self.assertTrue(stats["diagnostics"])
        self.assertEqual(stats["failed"], 1)
        self.assertEqual(stats["violations"]["dx"], 1)
        missing = measure.compare(base, f, dict(base, last=3), f)
        self.assertFalse(measure.summarize([missing])["diagnostics"])

    def test_reject_changed_input_or_force(self):
        base = row()
        f = np.array([5., 5., 0., 0.])
        for key in ["first", "last", "contacts", "min_cs", "hammer_error_at", "dt", "key", "impulse", "wire_work"]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                measure.compare(dict(base, **{key: -2}), f, base, f)
        for value in (0., np.nan, -1., 4.):
            with self.assertRaises(ValueError):
                measure.compare(base, np.array([5., value, 0., 0.]), base, f)

    def test_planned_cases(self):
        rows = capture.grid().decode("ascii").splitlines()
        self.assertEqual(len(rows), 3432+5)
        self.assertEqual(rows[0], "3168")
        self.assertEqual(rows[3169], "66")
        self.assertEqual(rows[-1].split(), ["108", "127", "1", "1.0"])
        self.assertEqual(variants.edits("control"), [])
        with self.assertRaises(ValueError):
            variants.edits("reference-audio")


if __name__ == "__main__":
    unittest.main()
