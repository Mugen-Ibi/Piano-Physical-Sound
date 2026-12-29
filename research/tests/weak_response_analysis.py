"""R44b. Verify bit-level equality, strict pairing and the separation of the two factors."""

import unittest
from copy import deepcopy

import numpy as np

from research.experiments.velocity import panel
from research.experiments.velocity.law import sweeps
from research.experiments.velocity.weak import (
    abi,
    audio,
    checks,
    models,
    native,
    report,
)


class WeakResponse(unittest.TestCase):
    def test_grids(self):
        self.assertEqual((len(native.schedule()), len(set(native.schedule()))), (75, 75))
        self.assertEqual((len(abi.schedule()), len(set(abi.schedule()))), (480, 480))
        self.assertEqual(len(models.edits("joint")), 2)
        self.assertEqual(models.edits("joint"), models.edits("curve") + models.edits("edge")[1:])
        self.assertEqual(models.edits("shift"), models.edits("edge")[:1])
        with self.assertRaises(ValueError):
            models.edits("other")

    def test_work_boundary(self):
        speeds = np.tile(np.linspace(0.06, 0.86, 127, dtype=np.float32), (88, 1))
        edge, curve = checks.masks(speeds, 88, 100)
        np.testing.assert_array_equal(edge, np.arange(1, 128) < 32)
        self.assertTrue(curve[0] and not curve[31])
        data = {(0, 100, 100, 88): {n: {"changed": []} for n in models.NAMES}}
        checks.verify_changes(data, speeds)
        data[0, 100, 100, 88]["joint"]["changed"] = [32]
        with self.assertRaises(ValueError):
            checks.verify_changes(data, speeds)
        for d in range(60, 141):
            early, _ = checks.masks(speeds, 88, d)
            self.assertTrue(early[0] and not early[-1])

    def test_signed_zero(self):
        signal = np.ones((127, sweeps.LENGTH, 2), dtype=np.float32)
        signal[77, 20, 0] = 0.0
        other = signal.copy()
        other[77, 20, 0] = -0.0
        a, b = panel.observe(signal, signal), panel.observe(other, signal)
        self.assertEqual(a["attack"], b["attack"])
        self.assertEqual(b["changed"], [78])
        panel.validate({"control": a, "test": b}, ("control", "test"))
        b["changed"] = []
        with self.assertRaises(ValueError):
            panel.validate({"control": a, "test": b}, ("control", "test"))

    def test_effect(self):
        def row(value):
            r = {}
            for k, v in zip(("real", *models.NAMES), value, strict=True):
                r[k] = {"level": v, "attack": -v / 2, "bright": v + 1}
            return r

        a = row([10.0, 9.0, 9.0, 11.0, 11.0, 13.0])
        b = row([0.0] * 6)
        r = report.inspect_pairs([(a, b)])
        self.assertEqual(r["interaction_span"]["absolute"], [0.0, 0.0, 0.0])
        self.assertEqual(r["interaction_absolute"]["absolute"], [2.0, 2.0, 1.0])
        self.assertEqual(r["change"][4], [2.0, 2.0, 1.0])

    def test_control(self):
        original = {"control": {"hash": "a"}, "id": "key"}
        row = {"id": "key", "v": 32, **{k: {"hash": "a"} for k in models.NAMES}}
        ref = {**original, "v": 32}
        audio.verify([row], [ref])
        other = deepcopy(row)
        other["joint"]["hash"] = "b"
        with self.assertRaises(ValueError):
            audio.verify([other], [ref])
        other["v"] = ref["v"] = 31
        audio.verify([other], [ref])
        with self.assertRaises(ValueError):
            audio.verify([other], [])
        other["shift"]["hash"] = "b"
        with self.assertRaises(ValueError):
            audio.verify([other], [ref])

    def test_limits(self):
        empty = {n: [] for n in models.NAMES}
        dynamic = {s: {"over": [0] * 6, "holds": [False] * 5} for s in ("b1", "maps")}
        fields = {"results": {n: {} for n in models.NAMES[1:]}}
        changes = [[0.0, 0.0, 0.0], [0.0, 0.0, 0.0], [-0.5001, 0.1, 0.0], [-0.50, 0.1, 0.0], [-1.0, 0.1, 0.0]]
        high = deepcopy(changes)
        high[2][2] = 0.5
        high[4][2] = 0.5001
        comparisons = {
            s: {"spans": {endpoints: {"all": {"change": changes}, "high": {"change": high}}}}
            for s, endpoints in (("b1", "12-111"), ("maps", "P-F"))
        }
        result = report.flags(dynamic, comparisons, fields, empty)
        self.assertTrue(result["edge"]["follow_up"])
        self.assertFalse(result["curve"]["follow_up"])
        self.assertFalse(result["joint"]["follow_up"])
        self.assertEqual(result["joint"]["holds"], ["b1_high_strike", "maps_high_strike"])
        empty["edge"].append("speed")
        self.assertFalse(report.flags(dynamic, comparisons, fields, empty)["edge"]["follow_up"])


if __name__ == "__main__":
    unittest.main()
