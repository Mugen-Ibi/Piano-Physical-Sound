"""No real PE is executed. Exercise capture and replay with a synthetic clock."""
from collections import Counter
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import trial as t


class Design(unittest.TestCase):
    def test_mirrors(self):
        jobs = list(t.schedule())
        self.assertEqual(len(jobs), 60)
        self.assertEqual(jobs, list(t.schedule()))
        positions = Counter()
        for i in range(0, 60, 10):
            forward = jobs[i:i+5]
            reverse = jobs[i+5:i+10]
            self.assertEqual({j["arm"] for j in forward}, set(t.ARMS))
            for a, b in zip(forward, reversed(reverse), strict=True):
                self.assertEqual(a["arm"], b["arm"])
                self.assertEqual(a["order"], b["order"][::-1])
                self.assertEqual(a["round"] + 1, b["round"])
        for i, j in enumerate(jobs):
            self.assertEqual(j["round"], i // 5)
            self.assertEqual(j["order"], jobs[i - i % 5]["order"])
            positions[j["arm"], j["order"], i % 5] += 1
        self.assertEqual(len(positions), 50)
        self.assertEqual(set(positions.values()), {1, 2})
        self.assertEqual(sum(j["order"] == "AB" for j in jobs[::10]), 3)

    def test_contrasts(self):
        r = dict(original=[9, 14], archive=[6, 9], order=[5, 7], pad=[9, 8], self=[7, 7])
        s = dict.fromkeys(t.ARMS, [10, 10])
        c = t.contrasts([r, s], [False, True])
        d = c["original_minus_pad"]
        self.assertEqual(d["all"]["values"], [6, 0])
        self.assertEqual(d["mirror_mean"]["median"], 3)
        self.assertEqual(d["BA"]["total"], 6)
        self.assertEqual(c["padA_minus_orderA"]["all"]["total"], 4)
        self.assertEqual(c["padB_minus_orderB"]["all"]["total"], 1)
        self.assertEqual(c["order_minus_pad"]["all"]["total"], 3)
        self.assertEqual(sum(c[k]["all"]["total"] for k in
                             ("original_minus_archive", "archive_minus_order", "order_minus_pad")), 6)

    def test_missing_exclusive(self):
        with patch("sys.argv", ["trial", "record", "forbidden"]), redirect_stdout(io.StringIO()),                 patch("sys.stderr", io.StringIO()), patch.object(t, "record") as recorder:
            with self.assertRaises(SystemExit):
                t.main()
            recorder.assert_not_called()


class Simulation(unittest.TestCase):
    def setUp(self):
        t.WORK.mkdir(exist_ok=True, parents=True)
        tmp = tempfile.TemporaryDirectory(dir=t.WORK)
        self.addCleanup(tmp.cleanup)
        self.dest = Path(tmp.name) / "mock"
        case = t.CASE._replace(blocks=1600)
        stream = [e for e in t.STREAM if e[0] < case.frames]
        exe = Path(t.__file__)
        identity = dict(path=str(exe), sha256=t.build.digest(exe))
        self.plan = dict(jobs=list(t.schedule()), binaries={k: dict.fromkeys("AB", identity) for k in t.ARMS},
                         hz=9600000, msvc=123, input=t.sha(t.q.run.encode(case, stream)), pcm=t.sha(b"mock"))
        self.enterContext(patch.object(t, "CASE", case))
        self.enterContext(patch.object(t, "STREAM", stream))
        self.enterContext(patch.object(t, "manifest", return_value=self.plan))
        self.fake = self.enterContext(patch.object(t.q.run, "execute", side_effect=self.execute))
        self.enterContext(redirect_stdout(io.StringIO()))

    def execute(self, exe, backend, case, data, trace):
        # Exactly 6400 ticks is on time, 6401 misses. Alternate by actual launch position.
        calls = [(6400, 100)] * case.blocks
        if self.fake.call_count % 2 == 0:
            calls[3] = (6401, 101)
        empty = [(1, 1)] * t.stats.EMPTY
        trace.write(b"".join(struct.pack("<QQ", *sample) for sample in calls + empty))
        meta = dict(hz=self.plan["hz"], msvc=123, backend=backend, playback=[0]*3, peak=.1, thread_id=1,
                    init_ticks=1, loop_ticks=1, cpu100=1, done=[], empty=empty)
        return meta, calls, b"mock"

    def test_cli_verification(self):
        with patch.object(t, "WORK", self.dest.parent):
            for args in (["record", "mock", "--exclusive"], ["replay", "mock"], ["verify", "mock"]):
                with patch("sys.argv", ["trial", *args]):
                    t.main()
            self.assertEqual(self.fake.call_count, 120)
            (t.WORK / "mock.json").write_bytes(b"{}")
            with patch("sys.argv", ["trial", "verify", "mock"]), self.assertRaisesRegex(ValueError, "differs"):
                t.main()

    def test_roundtrip(self):
        t.record(self.dest)
        self.assertEqual(self.fake.call_count, 120)
        summary = t.replay(self.dest)
        self.assertEqual(summary["calls"], 120 * 1600)
        for arm in t.ARMS:
            r = summary["results"][arm]
            self.assertEqual(r["misses"], [6, 6])
            self.assertEqual(r["worse"], 6)
            self.assertEqual(t.locations.account(r["windows"]), [6, 6])
            self.assertEqual(summary["deadlines"][arm]["AB"]["total"], 6)
            self.assertEqual(summary["deadlines"][arm]["BA"]["total"], -6)
        self.assertEqual(summary["deadlines"]["original_minus_pad"]["all"]["values"], [0] * 12)
        with self.assertRaises(FileExistsError):
            t.record(self.dest)
        raw = self.dest / "samples.bin"
        with raw.open("ab") as f:
            f.write(b"x")
        with self.assertRaisesRegex(ValueError, "Changed plan"):
            t.replay(self.dest)
        self.refresh()
        with self.assertRaisesRegex(ValueError, "Trailing data"):
            t.replay(self.dest)

    def refresh(self):
        (self.dest / "done.json").write_text(json.dumps(dict(files=t.q.confirm.checksums(self.dest))))

    def test_bad_log_with_updated_checksum(self):
        t.record(self.dest)
        log = self.dest / "runs.jsonl"
        lines = log.read_text().splitlines()
        row = json.loads(lines[0])
        for field, value in (("exe", "bad"), ("offset", 9), ("input", "bad"), ("pcm", "bad"),
                             ("side", row["side"][::-1] + "!"), ("index", 1)):
            lines[0] = json.dumps({**row, field: value})
            log.write_text("\n".join(lines))
            self.refresh()
            with self.assertRaisesRegex(ValueError, "identity"):
                t.replay(self.dest)

    def test_changed_exe_prevents_launch(self):
        self.plan["binaries"]["original"]["A"]["sha256"] = "changed"
        with self.assertRaisesRegex(ValueError, "before launch"):
            t.record(self.dest)
        self.fake.assert_not_called()
        self.assertFalse((self.dest / "done.json").exists())


if __name__ == "__main__":
    unittest.main()
