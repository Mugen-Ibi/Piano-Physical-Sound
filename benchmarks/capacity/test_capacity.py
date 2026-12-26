"""Check the schedule and reduction without compiling the engine or requiring Windows."""
import io
import struct
import unittest

from cases import BLOCKS, RATES, Case, cases, events
from report import decision, primary
from stats import EMPTY, GROUP, RUN, dist, paired, summarize, worst_load


class Capacity(unittest.TestCase):
    def test_joint_cutoff(self):
        pairs = [((100, 100), b) for b in [(80, 80), (80, 81), (101, 79), (110, 110), (99, 100)]]
        self.assertEqual(decision(pairs), dict(both_lower=2, both_higher=1, both_20pct_lower=1))

    def test_primary_trace(self):
        trace = io.BytesIO(b"zero")
        trace.seek(4)
        names = ["a", "b"]
        orders = [names, names[::-1]] * 10
        for order in orders:
            for name in order:
                trace.write(struct.pack("<QQ", 99, 99) * 3)
                trace.write(struct.pack("<QQ", 5, 10) if name == "a" else struct.pack("<QQ", 4, 8))
                trace.write(bytes(EMPTY * 16))
        row = dict(case=Case("chord", 1000, 100, 88, 4), trace_offset=4, order=orders,
                   results={name: dict(groups=dict(all=[0] * len(GROUP))) for name in names})
        result = primary(row, trace, names)
        self.assertEqual(result["warm_tick_cycle_pairs"], [[[5, 10], [4, 8]]] * 20)
        self.assertTrue(result["passed"])
        row["results"]["b"]["groups"]["all"][1] += 1
        self.assertFalse(primary(row, trace, names)["passed"])

    def test_rank(self):
        self.assertEqual(dist(range(1, 1001)), [500.5, 500.5, 950, 990, 999, 1000])
        self.assertEqual(dist([0]), [0] * 6)
        self.assertEqual(worst_load([1, 3, 5, 1], 2, 2), 200)
        self.assertIsNone(worst_load([1], 2, 2))

    def test_misses(self):
        # 10 ticks per call. Equality meets the deadline. Two late calls
        # accumulate 4 ticks before a short call, then 1 tick after recovery.
        case = Case("chord", 1000, 100, 1, 10)
        ticks = [10, 11, 13, 2, 10, 10, 11, 10, 10, 10]
        meta = dict(hz=100, msvc=1, thread_id=1, cpu100=100000, loop_ticks=sum(ticks), init_ticks=0,
                    before=[], ready=[], done=[], construction=[], playback=[], destruction=[])
        data = [(meta, [(t, 3 * t) for t in ticks])]
        s = summarize(case, [(0, 1, 21, 82)], data)
        self.assertEqual(s["loop_cpu_pct"], 1)
        self.assertEqual(s["groups"]["all"][:3], [10, 3, 30])
        self.assertEqual(s["groups"]["warm"][:2], [7, 1])
        self.assertEqual(s["groups"]["strike"][0], 1)
        r = dict(zip(RUN, s["trials"][0], strict=True))
        self.assertEqual((r["worst_index"], r["max_consecutive"], r["max_backlog_us"]), (2, 2, 40000))
        self.assertEqual((r["max_load_100ms_pct"], r["max_load_1s_pct"]), (130, 97))
        self.assertTrue(all(delta == [0, 0, 0] for delta in paired(s, s).values()))
        meta["empty"] = [(1, 2)] * EMPTY
        control = summarize(case, [(0, 1, 21, 82)], data)
        self.assertEqual(control["groups"], s["groups"])
        self.assertEqual(control["trials"], s["trials"])
        self.assertEqual(control["empty"], [10000] * 6 + [2] * 6)
        self.assertAlmostEqual(control["empty_mean_pct_of_all_us"], 1000 / 97, places=4)

    def test_phase(self):
        # 192-frame calls do not generally end at 1024-frame multiples.
        case = Case("chord", 48000, 192, 1, 96)
        meta = dict(hz=1000000, msvc=1, thread_id=1, cpu100=0, loop_ticks=96, init_ticks=0,
                    before=[], ready=[], done=[], construction=[], playback=[], destruction=[])
        s = summarize(case, [(0, 1, 21, 82)], [(meta, [(1, 1)] * case.blocks)])
        self.assertEqual(s["groups"]["boundary"][0], 4)
        self.assertEqual(s["groups"]["ordinary"][0], 17)
        self.assertEqual(len(s["groups"]["all"]), len(GROUP))

    def test_grid(self):
        grid = list(cases("grid", 0))
        self.assertEqual(len(set(grid)), len(grid))
        for rate in RATES:
            moving = [c for c in grid if c.mode == "moving" and c.rate == rate]
            self.assertEqual(tuple(c.block for c in moving), BLOCKS)
            self.assertEqual(len({c.frames for c in moving}), 1)
            self.assertEqual(len({tuple(events(c, [])) for c in moving}), 1)
        burst = next(c for c in grid if c.mode == "burst")
        stream = list(events(burst, []))
        self.assertEqual({a for t, _, a, _ in stream if t == 0}, set(range(21, 109)))
        self.assertTrue(all(0 <= a[0] <= b[0] < burst.frames for a, b in zip(stream, stream[1:])))


if __name__ == "__main__":
    unittest.main()
