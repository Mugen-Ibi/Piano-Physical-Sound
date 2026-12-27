"""Known source, timing and factor-isolation checks for the R33b design."""
from copy import deepcopy
import unittest

import numpy as np

from research.experiments import frame_trial as trial
from research.experiments import structure
from research.framework.render import frame_at


class FrameTrialTest(unittest.TestCase):
    def test_single_factor_edits(self):
        self.assertEqual(trial.edits("base"), [])
        self.assertEqual(trial.edits("even"), structure.edits("even"))
        level, = trial.edits("weight")
        loss, = trial.edits("loss")
        self.assertIn("std::sqrt(factor)", level.after)
        self.assertNotIn("loss * factor", level.after)
        self.assertIn("loss * factor", loss.after)
        self.assertNotIn("std::sqrt(factor)", loss.after)
        self.assertEqual(2, len(trial.edits("flash")))
        self.assertEqual("piano.cpp", trial.edits("rest")[0].path)

    def signal(self, rate=48000):
        # The historical detector also visits a late window ending at 1.61 s.
        t = np.arange(2*rate)/rate-.1
        tone = np.sin(2*np.pi*440*t)*np.exp(-t*2)*(t >= 0)
        noise = .08*np.sin(2*np.pi*84*t)*np.exp(-t*7)*(t >= 0)
        return np.column_stack((tone+noise, tone-noise))

    def test_matches_old_overlapping_windows_and_mono(self):
        for rate in (44100, 48000):
            y = self.signal(rate)
            initial = trial.low_modes.measure(rate, y, .1)
            metrics = trial.values(rate, y, .1, 69, .092)
            self.assertEqual(list(trial.frame.levels(initial)), metrics["levels"]["main"])
            self.assertEqual(set(metrics["levels"]), set(trial.METHODS))
            self.assertAlmostEqual(metrics["origins"]["harmonic"], .1, delta=.01)
            self.assertNotEqual(metrics["levels"]["main"], metrics["levels"]["command"])
            self.assertLess(metrics["levels"]["mono"][0], metrics["levels"]["main"][0]-30)

    def test_only_denominator_change_cancels(self):
        tests = trial.values(48000, self.signal(), .1, 69)["levels"]
        for method in ("den+10", "den-10"):
            slope = np.diff(tests[method])[0]
            self.assertAlmostEqual(slope, np.diff(tests["main"])[0], delta=2.e-5)

    def test_unavailable_time_is_not_zero_padded(self):
        y = self.signal()[frame_at(.1):]
        levels = trial.values(48000, y, 0., 69)["levels"]
        self.assertNotIn("num-10", levels)
        self.assertIn("num+10", levels)

    def test_selection_is_paired_per_sensitivity(self):
        d = {"levels": {method: [1., 3.] for method in trial.METHODS}}
        record = dict(key=57, velocity=100, source="take1", group="test", measured=d,
                      model={name: deepcopy(d) for name in trial.TREATMENTS})
        other = deepcopy(record)
        other.update(source="take2", key=59)
        other["model"]["flash"]["levels"].pop("mono")
        result = trial.report([record, other])["test"]
        self.assertEqual(result["main"]["notes"], 2)
        self.assertEqual(result["mono"]["notes"], 1)
        check = result["mono"]["results"]["base-weight"]
        self.assertEqual(check["main_same_rows"]["decay"]["n"], 1)


if __name__ == "__main__":
    unittest.main()
