"""Checks for the R39q recorder and paired reducer, using synthetic observations."""
from collections import Counter
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import linked as q


class Linked(unittest.TestCase):
    def test_balanced_order_within_condition(self):
        for group in q.SEEDS:
            jobs = list(q.jobs(group))
            self.assertEqual(len(jobs), q.PAIRS[group] * 4 * len(q.profiles(group)))
            seen = Counter((j["case"], j["backend"], j["other"], j["order"][0] == q.BASE) for j in jobs)
            self.assertEqual(set(seen.values()), {q.PAIRS[group] // 2})
            for one, two in zip(jobs[::2], jobs[1::2]):
                self.assertEqual(one, dict(two, order=two["order"][::-1]))

    def test_frames(self):
        for group in q.SEEDS:
            for name, case in q.profiles(group).items():
                stream = q.events(name, case)
                times = [t for t, *_ in stream]
                self.assertEqual(sorted(times), times)
                self.assertTrue(0 <= times[0] <= times[-1] < case.frames)
                self.assertEqual(len({k for t, typ, k, _ in stream if typ == 1}), case.keys)
                if name == "shift":
                    self.assertEqual({v for t, kind, k, v in stream if kind == 2 and k == 67}, {0, 45, 96, 127})
                    self.assertEqual({t % case.block for t in times if t % 4800 in (0, 1)}, {0, 1})

    def test_preflight(self):
        with tempfile.TemporaryDirectory() as parent:
            p = Path(parent) / "probe"
            p.write_bytes(b"fixture")
            build = {q.BASE: {"executable": q.build.digest(p)}}
            h = q.sha(b"abc")
            q.verify_binary(q.SAME, p, build, b"abc", h)
            with self.assertRaises(ValueError):
                q.verify_binary(q.BASE, p, build, b"abd", h)
            p.write_bytes(b"different")
            with self.assertRaises(ValueError):
                q.verify_binary(q.SAME, p, build, b"abc", h)

    def test_late_and_order_are_separate(self):
        def observe(delay, scale):
            m = dict(done=[1, 2, 3, 4], cpu100=1500, playback=[0] * 3, empty=[(5, 10)] * q.stats.EMPTY,
                     hz=96000, loop_ticks=100, thread_id=4, init_ticks=12)
            return q.describe("cold", q.confirm.COLD, [], m, [(delay, scale), (66, 30)] + [(59, 29)] * 94)
        ref, test = observe(64, 50), observe(66, 55)
        self.assertEqual(ref["metrics"]["first_late"], 0)
        self.assertEqual(test["metrics"]["streak"], 2)
        pairs = [(ref, test, True), (ref, test, False)]
        self.assertEqual(q.summarize("cold", pairs)["flags"], dict(mean=True, p99=False, deadlines=True))
        self.assertEqual(q.summarize("cold", pairs)["misses"], [2, 4])
        pairs[1] = (test, ref, False)
        self.assertFalse(q.summarize("cold", pairs)["flags"]["deadlines"])

    def test_capture_and_corruption(self):
        small = q.cases.Case("chord", 48000, 64, 1, 256)

        def simulated_run(program, backend, case, data, trace):
            import struct
            samples = [(100, 301)] * case.blocks
            empty = [(2, 3)] * q.stats.EMPTY
            trace.write(b"".join(struct.pack("<QQ", t, c) for t, c in samples + empty))
            m = dict(hz=10000000, msvc=99, cpu100=20, playback=[0] * 3, empty=empty, backend=backend,
                     peak=1., done=[0] * 4, thread_id=1, loop_ticks=100, init_ticks=1)
            return m, samples, b"consistent"

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            exe = root / "dummy"
            exe.write_bytes(b"recorder-test")
            paths = dict.fromkeys([q.BASE, q.OTHER, q.SAME], exe)
            meta = {k: dict(executable=q.build.digest(exe), revision=v) for k, v in q.VERSIONS.items()}
            with (mock.patch.object(q, "binaries", return_value=(paths, meta)),
                  mock.patch.object(q, "profiles", return_value=dict(tiny=small)),
                  mock.patch.dict(q.PAIRS, short=2),
                  mock.patch.object(q.run, "execute", side_effect=simulated_run)):
                folder = root / "mock"
                q.record(folder, "short")
                r = q.replay(folder)
                self.assertEqual(len(r["results"]), 4)
                self.assertTrue(all(x["misses"] == [0, 0] for x in r["results"]))
                with (folder / "samples.bin").open("ab") as f:
                    f.write(b"0")
                with self.assertRaises(ValueError):
                    q.replay(folder)


if __name__ == "__main__":
    unittest.main()
