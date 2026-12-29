"""A11 unit tests. No compiler, engine, device or historical samples needed."""
import io
import struct
import unittest
import a11


class A11(unittest.TestCase):
    def test_schedule(self):
        jobs = list(a11.schedule())
        self.assertEqual(jobs, list(a11.schedule()))
        self.assertCountEqual([(tuple(j["names"]), j["phase"]) for j in jobs],
                              [(a11.BASE, p) for p in (0, 64, 127)] + [(a11.SAME, 0), (a11.OPT, 0)])
        self.assertEqual(sum(len(j["order"]) * 2 for j in jobs), 104)
        for j in jobs:
            self.assertEqual(len(j["order"]), 4 if tuple(j["names"]) == a11.BASE else 20)
            for first, second in zip(j["order"][::2], j["order"][1::2], strict=True):
                self.assertCountEqual(first, j["names"])
                self.assertEqual(first, second[::-1])

    def test_phases(self):
        c = a11.REPEAT
        unshifted = list(a11.cases.events(c, []))
        for p in (0, 64, 127):
            seq = a11.workload(c, p)
            self.assertEqual([(t-p, k, a, b) for t, k, a, b in seq], unshifted)
            roles, boundary, strikes = a11.partition(c, seq)
            self.assertEqual(strikes, [p // 64 + 750*i for i in range(120)])
            self.assertEqual(sum(boundary), 5625)
            self.assertEqual(sum(boundary[s] for s in strikes), 15 if p else 0)
            self.assertEqual([roles.count(k) for k in a11.FIELDS], [1, 119, 120, 120, 120, 120, 120, 89280])
            self.assertEqual({t % 64 for t, k, *_ in seq if k == 1}, {p % 64})
            self.assertEqual({t % 64 for t, k, *_ in seq if k == 0}, {(p+32) % 64})
            self.assertLess(seq[-1][0], 5760000)
        with self.assertRaises(ValueError):
            a11.workload(c, 1)

    def test_boundary_and_misses(self):
        c = a11.cases.Case("repeat", 96000, 64, 1, 32)
        seq = [(0, 1, 21, 82), (640, 0, 21, 0), (1023, 1, 21, 82)]
        samples = [(64 + int(i in (0, 10, 15, 16, 19, 31)), 96) for i in range(32)]
        out = a11.breakdown(c, seq, [({"hz": 96000}, samples)])
        self.assertEqual(out["strike_boundary_count_per_trial"], 1)
        self.assertEqual(out["groups"]["strike"]["boundary"][:2], [1, 1])
        self.assertEqual(out["groups"]["other"]["boundary"][:2], [1, 1])
        self.assertEqual(list(out["misses_per_trial"][0].values()), [1, 1, 1, 0, 0, 1, 1, 1])
        self.assertEqual(out["five_block_count"], 2)
        self.assertEqual(out["five_block_cycles"], [480]*6)
        with self.assertRaises(ValueError):
            a11.partition(c, seq + [(128, 1, 21, 82)])

    def test_trace_and_input_checks(self):
        c = a11.CHORD
        names = list(a11.SAME)
        job = dict(names=names, phase=0, case=list(c), order=[names, names[::-1]])
        raw = io.BytesIO(b"header")
        raw.seek(6)
        meta = dict(hz=10000000, msvc=1, thread_id=2, loop_ticks=1, cpu100=1, init_ticks=1,
                    before=[], ready=[], done=[], construction=[], playback=[0, 0, 0], destruction=[])
        row = dict(trace_offset=6, input=a11.sha(a11.run.encode(c, a11.workload(c, 0))),
                   sha256="test", metas={n: [meta, meta] for n in names})
        for order in job["order"]:
            for n in order:
                ticks = 3334 if n == names[0] else 3333
                raw.write(struct.pack("<QQ", ticks, 30)*c.blocks)
                raw.write(struct.pack("<QQ", 1, 2)*a11.stats.EMPTY)
        out = a11.reduce_row(raw, job, row)
        self.assertEqual(raw.tell(), len(raw.getvalue()))
        self.assertEqual([out["results"][n]["groups"]["all"][1] for n in names], [6144, 0])
        self.assertEqual(out["primary"]["warm_tick_cycle_pairs"][0][0][0], (3072-900)*3334)
        with self.assertRaises(ValueError):
            a11.reduce_row(raw, job, dict(row, input="wrong"))
        with self.assertRaises(ValueError):
            a11.reduce_row(io.BytesIO(raw.getvalue()[:-1]), job, row)
        meta["playback"] = [1, 12, 1]
        with self.assertRaises(ValueError):
            a11.reduce_row(raw, job, row)


if __name__ == "__main__":
    unittest.main()
