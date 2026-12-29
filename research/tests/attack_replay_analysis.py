"""The R31 port must preserve the timing budget and the test inputs."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.benchmarks.attack import replay


class Attack(unittest.TestCase):
    def test_scenarios(self):
        cases = list(replay.fb.cases())
        self.assertEqual(len(cases), 18)
        self.assertEqual(len(set(cases)), len(cases))
        self.assertEqual(set(c[-1] for c in cases), {0, 1, 2})
        self.assertEqual(replay.fb.METRICS[5], "tail")

    def test_deadline_inclusive_and_cold(self):
        def row(cpu, ticks):
            return [cpu, ticks-2, 17, 2]+[7, 12]*5
        runs = [{"hz": 960000, "raw": [row(50, 320), row(4, 321), row(6, 319)]},
                {"hz": 960000, "raw": [row(60, 322), row(6, 320), row(8, 321)]}]
        a = replay.stats(runs, 32)
        self.assertEqual((a["calls"], a["late"], a["by_run"]), (6, 3, [1, 2]))
        self.assertEqual(a["data"]["cold_cycles"]["median"], 72.)
        self.assertEqual(a["data"]["warm_cycles"]["median"], 23.)
        self.assertEqual(a["data"]["cycles"]["p999"], 77.)

    def test_malformed_timing(self):
        row = b"1 2 "*7+b"\n"
        self.assertEqual(replay.inspect(b"48000 2\n"+row*2, 2)[0], 48000)
        for line in (b"0 2\n"+row*2, b"48000 2\n"+row, b"48000 2\n"+row+b"1 2"):
            with self.assertRaises(ValueError):
                replay.inspect(line, 2)

    def test_different_follow_up_intervals(self):
        signal = [21, 19, 12, 2, 5, 5, 7, 7, 101, 16, 901, 26, 93, 25]
        b = [*signal[:8], 201, 6, 501, 6, 90, 125]
        m = replay.stats([{"hz": 96000, "raw": [signal, b]}], 64)["data"]
        self.assertEqual(m["warm_transition_cycles"]["median"], 201)
        self.assertEqual(m["cold_transition_cycles"]["median"], 101)
        self.assertEqual(m["warm_tail_cycles"]["median"], 501)
        self.assertEqual(m["tail_cycles"]["median"], 701)

    def test_balanced_order(self):
        jobs = replay.schedule(12, 7, 3109)
        self.assertEqual(len(jobs), 18*12)
        self.assertEqual(jobs, replay.schedule(12, 7, 3109))
        self.assertNotEqual(jobs, replay.schedule(12, 7, 3110))
        for a, b in zip(jobs[::2], jobs[1::2], strict=True):
            self.assertEqual(a["case"], b["case"])
            self.assertEqual(a["index"]+1, b["index"])
            self.assertEqual(a["order"], b["order"][::-1])
            self.assertEqual(set(a["order"]), set(replay.VERSIONS))
        for n, count in ((3, 7), (2, 1), (0, 3), (12, 129)):
            with self.assertRaises(ValueError):
                replay.schedule(n, count, 1)

    def test_archived_edits(self):
        edits = replay.r31_edits()
        self.assertEqual(len(edits), 7)
        self.assertTrue(all(e.path == "physics/strings.cpp" for e in edits))
        body = "".join(e.after for e in edits)
        self.assertIn("ATELIER_FORCE_INLINE", body)
        self.assertIn("Blow::weighted", body)
        self.assertIn("contactWeight[2] == 1", body)
        self.assertNotIn("__forceinline", body)
        with self.assertRaises(ValueError):
            replay.record_model("formula not present")


if __name__ == "__main__":
    unittest.main()
