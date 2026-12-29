"""Fast checks of the R10 probe and its paired contact diagnostics."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import restrike as r


def row(**overrides):
    data = dict(k=21, v1=127, v2=1, rail=1, soft=0, phase=3, interval=4200, first=0, last=100,
                compression=-.001, finalvh=-.1, peak=8., impulse=.01, lateImpulse=0, rate=48000, limit=1200,
                modalEnd=.05, hammerEnd=.01, old=.04, launch=.03)
    return {k: str(v) for k, v in (data | overrides).items()}


class ContactProbe(unittest.TestCase):
    def test_requires_one_instrumentation_site(self):
        line = "vh -= dt * force / mass;"
        current = "vh -= dt * force / felt.mass;"
        self.assertEqual(r.instrument(line).count("obs.observe"), 1)
        self.assertEqual(r.instrument(current).count("obs.observe"), 1)
        for code in ("", line + line, line + current, current + current):
            with self.assertRaises(ValueError):
                r.instrument(code)

    def test_miss_differs_from_delayed_hit(self):
        missed = row(first=-1, last=-1, finalvh=.04, impulse=0, peak=0)
        late = row(first=1200, last=1250, lateImpulse=.01)
        result = r.summarize([missed, late, row(compression=.0002)], 48000)
        self.assertEqual(result["miss"], 1)
        self.assertEqual(result["still_ascending"], 1)
        self.assertEqual(result["still_compressed"], 1)
        self.assertEqual(result["first_max_ms"], 25)
        self.assertEqual(result["late_impulse_cases"], 1)

    def test_force_deadline_is_exclusive(self):
        a = r.dense_summary([row(last=1199), row(last=1200)])
        self.assertEqual(a["beyond_candidate"], 1)

    def test_energy_growth_is_reported(self):
        a = r.dense_summary([row(), row(modalEnd=.08)])
        self.assertEqual(a["energy_ratio_above_one"], 1)
        self.assertAlmostEqual(a["max_energy_ratio"], .09 / .07)

    def test_rejects_invalid_measurements(self):
        for bad in (row(first=12, last=5), row(first=-1), row(peak="nan")):
            with self.assertRaises(ValueError):
                r.summarize([row(), bad], 48000)

    def test_weight_error_has_common_reference(self):
        entry = dict(strings=2, cc=127, ref=4, n=1, S_err=2, P_err=0, S_share=.2, P_share=0)
        a = r.weight_summary([entry])["2/127"]
        self.assertEqual(a["live50_abs_error_over_sum"], .5)
        self.assertEqual(a["project_abs_error_over_sum"], 0)
        with self.assertRaises(ValueError):
            r.weight_summary([entry, entry])

    def test_pairs_share_event_times(self):
        for mismatch in ([], [row(interval=4201)], [row(soft=1)]):
            with self.assertRaises(ValueError):
                r.compare([row()], mismatch)
        result = r.compare([row()], [row(impulse=.012)])
        self.assertEqual(result["different_impulses"], 1)
        self.assertAlmostEqual(result["maximum_absolute_delta_Ns"], .002)


if __name__ == "__main__":
    unittest.main()
