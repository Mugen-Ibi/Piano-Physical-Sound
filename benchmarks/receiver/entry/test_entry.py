"""Synthetic matcher tests for the timing audit. These do not start a clock or load an engine."""

import hashlib
import io
import json
import unittest

import numpy as np
import report as r


class Timing(unittest.TestCase):
    def test_order(self):
        planned = r.planned(list(range(336)), "formal")
        self.assertEqual(sorted(planned), list(range(336)))
        self.assertNotEqual(planned, list(range(336)))
        for u in range(6):
            for v in range(u + 1, 6):
                self.assertEqual(sum(row.index(u) < row.index(v) for row in r.SLOTS), 3)

    def test_strict_boundaries(self):
        base = np.full((6, 100, 3), 100, dtype=np.int64)
        other = base + 5
        other[:, 98, :] = 110
        other[:, 99, :] = 250
        before = r.ranks(base)[0]
        at = r.thresholds(before, r.ranks(other)[0])
        self.assertFalse(any(at["decision"].values()))
        self.assertFalse(any(at["rounds"].values()))
        over = r.thresholds(before, r.ranks(other + 1)[0])
        self.assertTrue(all(over["decision"].values()))
        self.assertEqual(over["rounds"]["worse_median"], 6)
        self.assertEqual(over["rounds"]["worse_p99"], 6)
        below = base - 6
        below[3:] += 2
        self.assertFalse(r.thresholds(before, r.ranks(below)[0])["rounds"]["below_minus_five"])
        self.assertTrue(r.thresholds(before, r.ranks(below - 1)[0])["rounds"]["below_minus_five"])

    def test_alignment(self):
        spec = {
            "case": "entry0",
            "id": "test",
            "calls": 256,
            "ev": [[128 * 127, 1, 60, 100]],
            "n": 127,
            "hz": 48000,
        }
        expected = np.zeros(256, dtype=r.SAMPLE)
        expected["events"][128] = 1
        expected["cpu"][:] = 2
        expected["ticks"][:] = 20000
        expected["cycles"][:] = 22
        output = io.BytesIO()
        events = []
        for j, s in enumerate(r.SLOTS):
            for t in s:
                row = expected.copy()
                if j in (0, 1) and t == 1:
                    row["ticks"][128] = 30000
                b = row.tobytes()
                events.append(
                    json.dumps(
                        {
                            "rep": j,
                            "case": "test",
                            "v": r.plan.TAGS[t],
                            "parent": "base",
                            "sha": "b" * 64,
                            "ticks_hash": hashlib.sha256(b).hexdigest(),
                            "position": output.tell(),
                        }
                    )
                )
                output.write(b)

        def decode():
            output.seek(0)
            return r.decode(0, "base", spec, iter(events), output, 6)

        values, order, counts, _ = decode()
        data = r.analyze(spec, values, order, counts, 10000000)
        alerts = data["strike"]["pairs"]["P-E"]
        self.assertEqual(alerts["misses"], [0, 2])
        self.assertEqual(alerts["added"], [1, 1, 0, 0, 0, 0])
        self.assertEqual(r.flags(alerts), ["misses", "p50", "p99"])
        self.assertEqual(data["following"]["pairs"]["P-E"]["calls"], 24)
        self.assertEqual(data["all"]["pairs"]["P-E"]["calls"], 6 * 256)
        self.assertEqual(r.combined([alerts])["additional"], 2)
        self.assertEqual(data["strike"]["pairs"]["D0-T0"]["misses"], [0, 0])
        events[0], events[1] = events[1], events[0]
        with self.assertRaises(ValueError):
            decode()


if __name__ == "__main__":
    unittest.main()
