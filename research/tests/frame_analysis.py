"""Common-window selection, equal control cohorts and known residuals."""
from copy import deepcopy
import unittest

from research.experiments import frame as f
from research.experiments import polarization_metrics as pol


def example(key, a, b, flags=None):
    return dict(group="test", source=f"file{key}", key=key, velocity=46, real=[a, b],
                model={"base": [a-6, b-10], "gain": [a+1, b-3], "loss": [a-8, b-8]},
                mask=f.screen([a, b], -65, flags or []))


class FrameTest(unittest.TestCase):
    def test_boundaries_missing_and_flagged(self):
        self.assertTrue(f.screen([-55, -55], -65, [])["both"])
        self.assertFalse(f.screen([-55, -55], -64.999, [])["both"])
        self.assertTrue(f.screen([-54, -55.001], -98, [])["only_A"])
        self.assertTrue(f.screen([-55.001, -54], -98, [])["only_B"])
        self.assertFalse(f.screen([-10, -11], None, [])["ignoring_flags"])
        flags = f.screen([-43, -48], -63, ["offset"])
        self.assertFalse(flags["both"])
        self.assertTrue(flags["ignoring_flags"])
        with self.assertRaises(ValueError):
            f.screen([-50, -10], float("nan"), [])

    def test_same_notes_and_cancellation(self):
        rows = [example(k, -40, -45) for k in (57, 70, 71, 83, 84, 108)]
        rows += [example(59, -54, -56), example(60, -56, -54), example(61, -31, -42, ["offset"])]
        original = deepcopy(rows)
        group = f.assemble(rows, [("base", "gain"), ("base", "loss")])["test"]
        self.assertEqual(rows, original)
        self.assertEqual(group["counts"]["all"]["notes"], 9)
        self.assertEqual(group["counts"]["A"]["notes"], 7)
        self.assertEqual(group["counts"]["B"]["notes"], 7)
        self.assertEqual(group["counts"]["both"]["notes"], 6)
        self.assertEqual(group["counts"]["ignoring_flags"]["notes"], 7)
        for key in ("lower", "middle", "upper"):
            self.assertEqual(group["strata"][key]["keys"], 2)
        gain = group["changes"]["base-gain"]["both"]
        self.assertEqual(gain["decay"]["mean"], [-4., -4.])
        self.assertEqual(gain["decay"]["ci95"], [0., 0.])
        loss = group["changes"]["base-loss"]["both"]
        self.assertEqual(loss["decay"]["mae"], [4., 0.])
        self.assertEqual(loss["decay"]["change"], -4.)
        self.assertEqual(loss["A"]["worsened"], 6)

    def test_empty_and_single_key(self):
        r = example(57, -20, -54)
        self.assertEqual(f.stats([], "base", "loss"), {})
        self.assertIsNone(f.stats([r], "base", "loss")["decay"]["ci95"])

    def test_nonfinite_measurements_are_not_silent(self):
        with self.assertRaises(ValueError):
            f.error([-33, -43], [-24, float("inf")])

    def test_unintended_audio_change_is_detected(self):
        def row(k):
            return dict(key=k, instrument="test", velocity=50, synth="a", source=str(k),
                        ref_onset=0, ref_dbfs=-12, ref_db=[0], background_dbfs=-50, delta={"early": 1.})
        left = dict(version=1, split="dev", windows_ms=[], bands_hz=[], count=4,
                    rows=[row(k) for k in (40, 41, 79, 80)])
        right = deepcopy(left)
        for i in (1, 2):
            right["rows"][i]["synth"] = "b"
        self.assertEqual(pol.isolate(left, right, "field")["exact_negative_control"], 2)
        right["rows"][-1]["synth"] = "c"
        with self.assertRaisesRegex(ValueError, "outside"):
            pol.isolate(left, right, "field")


if __name__ == "__main__":
    unittest.main()
