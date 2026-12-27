"""A10e. Threshold, offsets, negative controls and future-packet separation."""

import unittest

import numpy as np

from research.experiments import prefix, prefix_suite
from research.framework.native import Event


class Stub:
    """Constant output, frame cursor and a configurable rail state."""

    def __init__(self, rail):
        self.rail = rail
        self.calls = []
        self.reset()

    def reset(self):
        self.pos = self.nevents = 0

    def state(self):
        return {
            "rail": self.rail[min(self.pos, len(self.rail) - 1)],
            "frames": self.pos,
            "events": self.nevents,
        }

    def process_into(self, out, events):
        self.calls.append((len(out), events))
        self.pos += len(out)
        self.nevents += len(events)
        out.fill(0.0)

    def render(self, frames, events):
        out = np.empty((frames, 2), dtype=np.float32)
        self.process_into(out, events)
        return out


class TestPrefix(unittest.TestCase):
    def test_strict_float32_threshold(self):
        engine = Stub([0, 0.01, prefix.LIFT, 0.121])
        self.assertEqual(
            prefix.first_lift(engine),
            {"offset": 2, "phase": 2, "before": prefix.LIFT, "after": 0.121},
        )
        self.assertEqual(engine.calls, [(1, [Event.cc(0, 64, 127)]), (1, []), (1, [])])
        self.assertEqual(prefix.first_lift(Stub([0, 0.5]))["offset"], 0)
        with self.assertRaises(ValueError):
            prefix.first_lift(Stub([0, 0.11, 0.1, 0.5]))

    def test_split_includes_first_frame_in_following_call(self):
        engine = Stub([0])
        actions = [Event.cc(1, 64, 100), Event.off(2, 28), Event.cc(3, 67, 0)]
        prefix.render(engine, 6, actions, 2)
        self.assertEqual(engine.calls, [(2, actions[:1]), (4, [Event.off(0, 28), Event.cc(1, 67, 0)])])
        with self.assertRaises(ValueError):
            prefix.render(engine, 6, [], 6)

    def test_first_and_last_in_absolute_frames(self):
        truth = np.zeros((5, 2), np.float32)
        part, extra = truth.copy(), truth.copy()
        part[2, 1] = -0.0
        extra[3, 0] = 0.25
        extra[4, 1] = 0.5
        checks = prefix.comparisons(truth, part, extra, 3)
        self.assertEqual(checks["cut_prefix"]["count"], 1)
        self.assertEqual(checks["cut_prefix"]["peak"], 0)
        self.assertEqual(checks["cut_prefix"]["first"], 2)
        self.assertEqual(checks["cut_suffix"]["count"], 0)
        self.assertEqual(checks["packet_prefix"]["count"], 0)
        self.assertEqual(checks["packet_suffix"]["first"], 3)
        self.assertEqual(checks["packet_suffix"]["last"], 4)
        self.assertEqual(checks["cut_vs_packet"]["count"], 3)

    def test_noop_and_controls(self):
        engine = Stub([0])
        rows = {}
        for strike in (True, False):
            for cc in (0, 127):
                row = rows[strike, cc] = prefix.probe(engine, 4000, 5, strike, cc)
                self.assertEqual(len(set(row["sha256"])), 1)
                self.assertFalse(row["before_cc"])
                full, cut, end, packet = engine.calls[-4:]
                self.assertEqual(full[1][-1], Event.cc(4000, 64, cc))
                self.assertEqual(len(full[1]), 3 if strike else 1)
                self.assertEqual(cut, (4005, full[1]))
                self.assertEqual(end, (prefix.TAIL, []))
                self.assertEqual(packet[1], full[1] + [Event.cc(4005, 67, 0)])
        summary = prefix.summarize(rows)
        self.assertEqual(len(summary), 4)
        self.assertEqual(summary["strike-127"]["cut_prefix"]["changed"], 0)

    def test_audit_rejects_inconsistent_waveform_claims(self):
        records, levels = {}, {}
        for rate in prefix.RATES:
            for backend in prefix.BACKENDS:
                levels[f"{rate}-{backend}"] = {"offset": 5, "before": 0.1, "after": 0.2, "phase": 5}
                for seconds in prefix.SECONDS:
                    for strike in (False, True):
                        for cc in (0, 127):
                            t = rate * seconds
                            records[f"{rate}-{backend}-{seconds}-{int(strike)}-{cc}"] = {
                                "t": t,
                                "cut": t + 5,
                                "strike": strike,
                                "cc64": cc,
                                "frames": t + 5 + prefix.TAIL,
                                "checks": {key: {"count": 0, "peak": 0, "rms": 0} for key in prefix.CHECKS},
                                "sha256": ["a" * 64] * 3,
                                "before_cc": False,
                            }
        data = {
            "schema": 1,
            "threshold": prefix.LIFT,
            "experiment": "A10e",
            "records": records,
            "levels": levels,
            "summary": prefix.summarize(records),
        }
        prefix_suite.check(data)
        row = records["96000-avx2-7-1-127"]
        row["sha256"][1] = "b" * 64
        with self.assertRaisesRegex(ValueError, "hash"):
            prefix_suite.check(data)
        row["checks"]["cut_prefix"].update(count=1, first=row["cut"], last=row["cut"])
        row["checks"]["cut_vs_packet"].update(count=1, first=row["cut"], last=row["cut"])
        data["summary"] = prefix.summarize(records)
        with self.assertRaisesRegex(ValueError, "interval"):
            prefix_suite.check(data)


if __name__ == "__main__":
    unittest.main()
