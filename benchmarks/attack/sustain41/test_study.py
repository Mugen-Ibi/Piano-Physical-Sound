"""Synthetic raw clocks and self controls for the A03 capture reader. No machine timing."""

import struct
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import study

io = study.trial.cap
q = study.trial.q
effects = study.trial.effects


def example(path, change=None):
    for name in ("a", "b"):
        (path / name).write_bytes(name.encode())

    def configuration():
        files = {io.BASE: path / "a", io.OTHER: path / "b", io.SAME: path / "a"}
        return (
            {"study": 1},
            files,
            {n: {"executable": q.build.digest(f)} for n, f in files.items() if n != io.SAME},
        )

    def run(exe, backend, case, data, stream):
        base = exe.name == "a"
        m = 1000 if base else 969
        samples = [(m, 2 * m)] * case.blocks
        timer = [(10, 20)] * q.stats.EMPTY
        for sample in samples + timer:
            stream.write(struct.pack("<QQ", *sample))
        meta = {
            "hz": 10000000,
            "msvc": 1,
            "backend": backend,
            "peak": 0.5,
            "playback": [0, 0, 0],
            "cpu100": 1000,
            "done": [1, 2, 3, 4],
            "empty": timer,
        }
        if change == "heap":
            meta["playback"][2] = 1
        return meta, samples, (b"a" if base or change != "bytes" else b"b") * (case.frames * 8)

    d = io.evidence("cold", 100, 4, ("avx2",))
    with patch.object(q.run, "execute", run):
        io.record(path / "calls", d, configuration)
    return d, configuration


class Regression(unittest.TestCase):
    def test_assignments(self):
        for name, count in (("cold", 384), ("short", 560), ("long", 32)):
            spec = study.STUDY.spec(name)
            jobs = spec["jobs"]
            self.assertEqual(len(jobs), count)
            self.assertEqual(study.STUDY.spec(name), spec)
            self.assertNotEqual(study.STUDY.spec(name, True)["jobs"], jobs)
            counts = Counter((r["backend"], r["other"], r["case"], r["order"][0]) for r in jobs)
            self.assertEqual(set(counts.values()), {study.trial.SIZES[name] // 2})
            for a, b in zip(jobs[::2], jobs[1::2], strict=True):
                self.assertEqual(dict(a, order=a["order"][::-1]), b)

    def test_exact(self):
        a = {"mean": [100, 100], "p99": [100, 100]}
        b = {"mean": [103, 103], "p99": [110, 110]}

        def outcome(v):
            return effects.exact([(True, a, v), (False, a, v)], False)[1]

        self.assertEqual(outcome(b), {"mean": False, "p99": False})
        self.assertEqual(outcome({"mean": [103, 104], "p99": [111, 110]}), outcome(b))
        self.assertEqual(outcome({"mean": [104, 104], "p99": [111, 111]}), {"mean": True, "p99": True})

    def test_history(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            design, configuration = example(path)

            def summary():
                return effects.summarize(io.paired_samples(path / "calls", design, configuration))

            out = summary()
            self.assertEqual(len(out["cases"]), 2)
            self.assertEqual(out["primary"][0]["change"], [-3.1, -3.1])
            self.assertTrue(out["primary"][0]["supports"])
            with (path / "calls/samples.bin").open("ab") as stream:
                stream.write(b"x")
            with self.assertRaises(ValueError):
                summary()

    def test_integrity(self):
        for failure in ("heap", "bytes"):
            with TemporaryDirectory() as folder:
                path = Path(folder)
                with self.assertRaises(ValueError):
                    example(path, failure)
                self.assertFalse((path / "calls/done.json").exists())

    def test_windows(self):
        case = q.REPEAT
        plan = effects.locations.classify(case, q.events("repeat127", case))
        a = [(6666, 8192)] * case.blocks
        b = a.copy()
        for i, name in enumerate(plan[0]):
            if name == "post1":
                b[i] = (6667, 9000)
        detail, means = effects.window_detail(case, plan, 10000000, a, b)
        self.assertEqual(detail["windows"]["post1"][1][:2], [120, 120])
        self.assertEqual(effects.locations.account(detail["by_edge"]), [0, 120])
        self.assertEqual(means[0]["post1"], [120 * 6666, 120 * 8192])


if __name__ == "__main__":
    unittest.main()
