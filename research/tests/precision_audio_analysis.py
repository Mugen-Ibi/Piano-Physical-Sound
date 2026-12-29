"""R38h controls. No instrument or recording required."""

import io
import unittest
from copy import deepcopy

from research.experiments.coupled.precision_audio import audio, report


class PrecisionAudio(unittest.TestCase):
    def test_strike_and_restrike_gates(self):
        single = dict(n=3432, diagnostics=True, combined=0, **{"pass": True})
        repeat = {k: dict(n=n, failed=0, violations={"dx": 0}) for k, n in (("ordinary", 792), ("stress", 396))}
        audio.gates(single, repeat)
        for key in repeat:
            for field, value in (("n", 0), ("failed", 1), ("violations", {"dx": 1})):
                bad = deepcopy(repeat)
                bad[key][field] = value
                with self.assertRaises(ValueError):
                    audio.gates(single, bad)
        with self.assertRaises(ValueError):
            audio.gates(dict(single, combined=1), repeat)

    def test_control_waveform_and_original_features(self):
        original = {"B": {"bright": 2.0}}
        row = dict(control=dict(bright=2.0, hash="a"), t=0, old=original["B"])
        prior = dict(row, A1={}, A3={})
        self.assertIn("A3", report.match(row, prior, original))
        with self.assertRaisesRegex(ValueError, "waveform"):
            report.match(dict(row, control=dict(bright=2.0, hash="b")), prior, original)
        bad = dict(row, control=dict(bright=3.0, hash="a"))
        with self.assertRaisesRegex(ValueError, "R37d"):
            report.match(bad, dict(prior, control=bad["control"]), original)

    def test_differences_before_aggregation(self):
        base = dict(level=1, attack=1, center=0, bright=2, late=3, peak=0.1, own=4, hash="x",
                    tail=0, pitch=1, erb=[-3] * 40)
        a = dict(base, level=2, attack=0, hash="a", pitch=None)
        b = dict(base, level=0, attack=2, hash="b", erb=[-4] * 40)
        d = report.difference([(a, base), (b, base)])
        self.assertEqual(d["level"]["median"], 0)
        self.assertEqual(d["level"]["median_abs"], 1)
        self.assertEqual(d["strike"]["max_abs"], 0)
        self.assertEqual(d["pitch"]["n"], 1)
        self.assertEqual(d["erb_mae"]["median"], 0.5)
        self.assertEqual(d["pcm_equal"], 0)

    def test_all_failure_messages(self):
        xml = io.StringIO('<testsuite><testcase name="hammer"><failure message="Failed"/>'
                          '<system-out>one\ntwo</system-out></testcase></testsuite>')
        messages = report.failures(xml, ["hammer"])["hammer"]
        self.assertEqual(messages[0]["attributes"]["message"], "Failed")
        self.assertEqual(messages[1]["text"], "one\ntwo")

    def test_unrounded_primary_limits(self):
        rows = []
        for source, lo, hi in (("b1", 12, 111), ("maps", "P", "F")):
            for v, dyn in enumerate((lo, hi)):
                silent = dict(level=0, bright=0)
                rows.append(dict(set=source, key=68, dyn=dyn, v=v, real=silent, control=silent,
                                 D1=dict(level=0.10 * v, bright=-0.10000001 * v)))
        expected = {k: {"holds": [False, True]} for k in ("b1", "maps")}
        for fields in report.primary(rows, ["control", "D1"], expected).values():
            self.assertEqual(fields["level"]["above_limit"], [False, False])
            self.assertEqual(fields["bright"]["above_limit"], [False, True])

    def test_no_cancellation(self):
        dynamics = {k: {"holds": [False, k == "b1"]} for k in ("maps", "b1")}
        strike = {k: {"high": {"above_half_db": [False, k == "maps"]}} for k in dynamics}
        tests = {"D1": {"issues": ["hammer"]}}
        static = {"results": {"D1": {"Iowa": {"hold": ["mean_erb_mae"]}, "Plath": {"hold": []}}}}
        self.assertEqual(report.flags(dynamics, strike, static, tests, 1, "D1"),
                         ["CTest_hammer", "maps_high_strike", "b1_span", "Iowa_mean_erb_mae"])


if __name__ == "__main__":
    unittest.main()
