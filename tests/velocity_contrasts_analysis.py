"""Paired dynamics and unrounded, source-specific hold criteria."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

import numpy as np

from research.experiments.velocity import contrasts, field
from research.framework import regression


def entry(label, velocity, value, *, pedal=0, key=60):
    old = {k: float(value) for k in contrasts.FIELDS}
    old.update(erb=[value]*40, alt=value, altBright=value)
    return dict(key=key, v=velocity, dyn=label, ped=pedal,
                real=deepcopy(old), control=deepcopy(old), test=deepcopy(old))


class Dynamics(unittest.TestCase):
    def test_no_cross_pedal_or_cross_key_pairs(self):
        low = entry("P", 3, 12)
        high = entry("F", 109, 27)
        missing = [entry("P", 4, 17, pedal=1), entry("F", 99, 14, key=61)]
        self.assertEqual(contrasts.pairs([*missing, high, low], "P", "F"), [(high, low)])
        self.assertEqual(contrasts.pairs(missing, "P", "F"), [])
        with self.assertRaises(ValueError):
            contrasts.pairs([high, low, high], "P", "F")
        with self.assertRaises(ValueError):
            contrasts.pairs([high, dict(low, v=111)], "P", "F")

    def test_threshold_before_rounding_and_gain_invariance(self):
        lo = entry("P", 1, -10.)
        hi = entry("F", 127, 0.)
        for row in (lo, hi):
            row["control"]["level"] += 5
        hi["test"]["level"] += .1000001
        sub = contrasts.detail([(hi, lo)], ["control", "test"])
        self.assertEqual(sub["above_limit"], [False, True])
        self.assertEqual(sub["absolute"][0][0], 0)
        self.assertEqual(sub["absolute"][1][0], .1)
        self.assertEqual(sub["both_worse"], [0, 0])
        hi["test"]["bright"] -= .15
        sub = contrasts.detail([(hi, lo)], ["control", "test"])
        self.assertEqual(sub["both_worse"], [0, 1])
        self.assertEqual(sub["sensitivity"], [[0, 0], [0, 0]])

    def test_same_side_of_each_boundary(self):
        whole = dict(level={"change": .1}, mean_erb_mae={"change": .05}, late={"change": .05})
        partial = {k: dict(keys=i, level={"change": .201}) for k, i in (("low", 19), ("mid", 20))}
        piano = dict(full=whole, regions=partial)
        self.assertEqual(field.flags(piano), ["mid_level"])
        piano["full"]["late"]["change"] = np.nextafter(.05, 1.)
        self.assertEqual(field.flags(piano), ["late", "mid_level"])

    def test_testcase_failure_is_not_skipped(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "results.xml"
            path.write_text('<testsuite><testcase name="a" status="run"><failure/></testcase>'
                            '<testcase name="b" status="run"/><testcase name="c"><skipped/></testcase></testsuite>')
            self.assertEqual(regression.parse(path), {"a": "failed", "b": "run", "c": "skipped"})
            path.write_text('<testsuite><testcase name="a"/><testcase name="a"/></testsuite>')
            with self.assertRaises(ValueError):
                regression.parse(path)


if __name__ == "__main__":
    unittest.main()
