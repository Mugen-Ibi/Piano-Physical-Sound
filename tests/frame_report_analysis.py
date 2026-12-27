"""R33b/c audit tests on numeric fixtures. No recordings or private artifacts."""
from copy import deepcopy
import unittest

from research.experiments import frame_report as report


def observation(key):
    signal = dict(levels={"main": [0., 0.], "mono": [0., 0.]}, origins={"main": .05})
    return dict(key=key, velocity=60, group="test", source=str(key), measured=signal,
                model={n: deepcopy(signal) for n in report.NAMES})


def render():
    measure = dict(power=[1., 1.], db=0., terms=[[1., 1., 0., -1., 0., 0.] for _ in range(2)])
    return dict(closure=dict(status="ok", peak=.5, max_abs=2e-5, rms_ratio=1e-4),
                shifted_peaks={k: .5 for k in report.SHIFTS[1:]}, direct_error=0.,
                measurements={k: deepcopy(measure) for k in report.SHIFTS})


class FrameReportTest(unittest.TestCase):
    def test_two_splits_count_keys(self):
        def group(n):
            return dict(counts=dict(both=dict(notes=21, keys=n)))
        stages = dict(dev=dict(groups=dict(a=group(8), b=group(10), c=group(9))),
                      check=dict(groups=dict(a=group(8), b=group(7), d=group(9))))
        self.assertEqual(report.eligible(stages), ["a"])

    def test_window_limit_and_strict_improvement(self):
        rows = [observation(57)]
        rows[0]["model"]["loss"]["levels"]["main"] = [.1, .10001]
        results = report.trial.report(rows)["test"]["main"]["results"]
        summary = report.primary(rows, results)
        self.assertEqual(summary["comparisons"]["base-loss"]["exceeds"], ["B"])
        self.assertFalse(summary["both_loss_contrasts_improve"])
        results["base-loss"]["decay"]["change"] = -.01
        with self.assertRaisesRegex(ValueError, "Inconsistent"):
            report.primary(rows, results)

    def test_matched_rows_and_missing_method(self):
        rows = [observation(57), observation(59)]
        rows[1]["model"]["even"]["levels"].pop("mono")
        rows[1]["model"]["weight"]["levels"]["main"][1] = 2.
        methods = report.sensitivity(report.trial.report(rows)["test"])
        self.assertEqual(methods["main"]["changes"][0], 1.)
        self.assertEqual(methods["mono"]["matched_main"][0], 0.)
        self.assertEqual(methods["num-10"], dict(notes=0, keys=0))

    def test_unusable_output_and_cancelled_energy(self):
        self.assertEqual(report.validate_render(render(), False), 0.)
        for key, value in (("peak", .68), ("rms_ratio", .000101), ("max_abs", .000021)):
            r = render()
            r["closure"][key] = value
            with self.assertRaisesRegex(ValueError, "mixture"):
                report.validate_render(r, False)
        r = render()
        r["measurements"]["-2"]["terms"][1][3] = 0.
        with self.assertRaisesRegex(ValueError, "closure"):
            report.validate_render(r, False)
        with self.assertRaisesRegex(ValueError, "support"):
            report.validate_render(render(), True)

    def test_count_one_reversal_per_strike(self):
        row = {n: render() for n in report.NAMES}
        data = row["loss"]["measurements"]
        data["0"]["db"] = -.5
        data["2"]["db"] = data["5"]["db"] = 1.
        result = report.interaction([row])
        self.assertEqual(result["contrasts"]["base-loss"]["reversals"], 1)
        self.assertEqual(result["cross_signs"]["base"][0], [1, 0])


if __name__ == "__main__":
    unittest.main()
