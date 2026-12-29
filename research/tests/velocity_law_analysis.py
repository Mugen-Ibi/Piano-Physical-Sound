"""R40c structural and metric controls. No reference archive is needed."""

import unittest
from copy import deepcopy

import numpy as np

from research.experiments.velocity.law import (
    acoustic_metrics,
    audio,
    diagnostics,
    models,
    steps,
    sweeps,
)
from research.framework.native import Event


class VelocityLaw(unittest.TestCase):
    def test_factors(self):
        self.assertEqual(len({str(models.edits(k)) for k in models.MODELS}), 8)
        self.assertEqual(models.edits("control"), [])
        for name in models.MODELS[1:]:
            (edit,) = models.edits(name)
            rendered = edit.apply(models.ANCHOR)
            self.assertIn("initial = launchSpeed", rendered)
            self.assertIn("vh = h *", rendered)
        self.assertEqual(
            set(models.UNSHIFTED) | {n for same in models.UNSHIFTED.values() for n in same}, set(models.MODELS)
        )

    def test_plan(self):
        for tag, total in (("primary", 72), ("rates", 30)):
            actual = steps.schedule(tag)
            self.assertEqual(len(actual), total)
            self.assertEqual(len(set(actual)), total)
        self.assertEqual(len(sweeps.jobs("unshifted")), 264)
        self.assertEqual(len(sweeps.jobs("observed")), 15)
        self.assertEqual(len(sweeps.jobs("endpoints")), 6 * len(set(sweeps.EXTREME)))

    def test_soft_control(self):
        trial = [{"id": "aa"}, None, 0.0, [Event.cc(0, 67, 0), Event.cc(0, 64, 127), Event.on(0, 67, 100)]]
        self.assertEqual(len(audio.unshifted([trial])), 1)
        trial[-1].append(Event.cc(100, 67, 1))
        with self.assertRaisesRegex(ValueError, "shifted"):
            audio.unshifted([trial])

    def test_acoustic_gate_applied_after_pairing(self):
        def make(real, control, work):
            return {
                k: {"attack": -4.0, "level": value + 4}
                for k, value in zip(("real", "control", "work"), (real, control, work))
            }

        pairs = [(make(10.0, 9.0, 8.5), make(0.0, 0.0, 0.0)), (make(20.0, 21.0, 21.5), make(1.0, 1.0, 1.0))]
        checks = acoustic_metrics.impulses(pairs, ("control", "work"))
        self.assertEqual(checks["absolute"], [1.0, 1.5])
        self.assertEqual(checks["signed"], [0.0, 0.0])
        self.assertEqual(checks["above_half_db"], [False, False])
        pairs[0][0]["work"]["attack"] -= 1.0e-8
        self.assertEqual(acoustic_metrics.impulses(pairs, ("control", "work"))["above_half_db"], [False, True])

    def test_waveform_equality(self):
        arrays = {k: np.zeros((7, 2), np.float32) for k in models.MODELS}
        sweeps.require_equivalence(arrays)
        arrays["command"][1, 0] = -0.0
        with self.assertRaisesRegex(ValueError, "Unshifted"):
            sweeps.require_equivalence(arrays)

    def test_endpoints(self):
        d = np.ones((3, 2, 127)) * np.arange(127)
        d[1, :, :] += 10.0
        d[2, :, :] += 11.0
        d[2, 1, 3] -= 1.25
        marked = diagnostics.view([21, 23, 24], 100, d)
        self.assertEqual(marked["body"], [[24, 4, -0.25]])
        self.assertEqual(marked["adjacent_pairs"], 127)
        self.assertEqual(marked["jump"], 1.0)
        self.assertEqual(marked["flags"]["body_large"], 1)
        self.assertEqual(marked["flags"]["body_small"], 1)
        self.assertEqual(marked["flags"]["attack_nonpositive"], 0)

    def test_independent_reduction(self):
        keys = sweeps.KEYS
        levels = np.zeros((88, 2, 127))
        levels[:] = np.arange(127) * 0.375
        extreme = {"key": 21, "velocity": 2, "db": 0.375}
        native = {
            "attack_0_20_ms": {"inversions": 0, "min_step": extreme, "max_step": extreme},
            "min_velocity_step": extreme,
            "max_velocity_step": extreme,
            "max_adjacent_key_jump": {"key": 22, "velocity": 1, "db": 0.0},
        }
        for a, b in ((1, 127), (16, 120), (32, 116), (60, 100), (76, 116)):
            native[f"span_{a}_{b}_db"] = dict.fromkeys(("min", "mean", "max"), (b - a) * 0.375)
        diagnostics.compare_steps(keys, levels, [native])
        bad = deepcopy(native)
        bad["span_76_116_db"]["max"] += 2.0e-8
        with self.assertRaisesRegex(ValueError, "mismatch"):
            diagnostics.compare_steps(keys, levels, [bad])

    def test_counter_consistency(self):
        summary = {
            "rate": 48000,
            "soft": 127,
            "dynamics": 60,
            "room": 100,
            "strikes": 11176,
            "pass": False,
            "inversions": 1,
            "jumps_above_6_db": 0,
        }
        case = (48000, 127, 60, "command")
        issue = {"rate": 48000, "inversion": {"key": 88, "velocity": 2, "db": -0.1}}
        self.assertEqual(steps.verify([issue, summary], 1, case), summary)
        for invalid in ([summary], [issue, issue, summary]):
            with self.assertRaises(ValueError):
                steps.verify(invalid, 1, case)
