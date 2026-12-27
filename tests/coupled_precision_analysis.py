"""R38e. Pin the observer, precision variants, transition audit and fixed limits."""

import unittest

from research.experiments.coupled.instrument import measure
from research.experiments.coupled.precision import (
    analysis,
    observer,
    repeat,
    replay,
    variants,
)
from research.framework import variant


class PrecisionAnalysis(unittest.TestCase):
    def test_injected_instruments(self):
        frozen = variant.git("show", f"{variants.SOURCE}:engine/{variants.PATH}").decode("utf8")
        images = set()
        for name in variants.MODELS:
            image = frozen
            for edit in variants.edits(name):
                self.assertEqual(edit.path, variants.PATH)
                image = edit.apply(image)
            self.assertNotIn("R38_MODE", image)
            self.assertNotIn("R38_HISTORY", image)
            self.assertIn("mode = Memory::" + variants.PRECISION[name[0]], image)
            self.assertEqual(image.count("precise = false;"), 3)
            self.assertEqual(image.count("initTransport();"), 1)
            self.assertEqual(image.count("setTransport();"), 1)
            self.assertEqual(image.count("material.store("), 1)
            images.add(image)
        self.assertEqual(len(images), 8)
        with self.assertRaises(ValueError):
            variants.edits("D99")

    def test_observer(self):
        code = observer.source()
        self.assertIn("switch_energy,switch_x", code)
        self.assertIn("Point getState(const Key &k, bool rounded", code)
        self.assertIn("observe.getState(k, true)", code)
        self.assertIn("k.precise && !rounded", code)
        self.assertIn("incorrect mirror", code)
        self.assertIn("double(float(k.reaction38.force))", code)
        self.assertEqual(analysis.HANDOFF, measure.GATES["wire_error"])

    def test_handoff(self):
        data = {
            "rate": 44100,
            "key": 66,
            "soft": 1,
            "bright": 1,
            "vel": 127,
            "handoff": 101,
            "active": 101,
            "frames": 1102,
            "switch_energy": 1.0e-8,
            "switch_x": -1.0e-10,
        }
        paired = [data, dict(data, switch_energy=1.0001e-8), dict(data, switch_energy=-1.0)]
        result = analysis.handoff(paired, "H1")
        self.assertEqual(result["over"], 1)
        self.assertEqual(result["n"], 3)
        self.assertEqual(result["switch_energy"]["positive"], 2)
        self.assertEqual(result["switch_x"]["max_at"][-1], 101)
        for n, record in (("H3", dict(data, handoff=-1)), ("M1", data), ("F1", data), ("D3", data)):
            with self.assertRaises(ValueError):
                analysis.handoff([record], n)
        clean = dict(data, switch_energy=0.0, switch_x=0.0, handoff=-1)
        self.assertEqual(analysis.handoff([clean], "D1")["n"], 0)
        self.assertEqual(analysis.handoff([dict(clean, active=1102)], "H3")["n"], 0)
        self.assertEqual(analysis.handoff([dict(clean, handoff=101)], "M1")["n"], 1)

    def test_second_strike(self):
        grid = repeat.grid()
        self.assertEqual(len(set(grid)), 1188)
        self.assertEqual(sum(t[5] >= 50 for t in grid), 792)
        self.assertEqual(len(repeat.stimulus().splitlines()), 1189)
        code = repeat.source()
        self.assertIn("continueBank(bank, 1, lift)", code)
        self.assertNotIn("k.step<", code)
        self.assertIn("k.precise && !rounded", code)
        self.assertIn("if (i == samples(5) && rail != 100)", code)
        self.assertIn("S,initGap,switch_in,horizon", code)
        self.assertEqual(code.count("int main"), 1)
        self.assertEqual(code.count("int frames = samples(100);"), 1)
        self.assertEqual(replay.violations(dict(replay.LIMITS)), [])
        self.assertEqual(replay.violations(dict(replay.LIMITS, switch_energy=1.0001e-8)), ["switch_energy"])
