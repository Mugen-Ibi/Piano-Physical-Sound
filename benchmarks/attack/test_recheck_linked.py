"""The second order must leave first-order replays reproducible."""
import unittest
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import recheck_linked as r
import report_linked as report

q = r.q


class Recheck(unittest.TestCase):
    def test_new_order_and_inputs(self):
        old = q.SEEDS.copy()
        prior = q.harness()
        with TemporaryDirectory() as work:
            base = Path(work)
            program = base/"exe"
            program.write_bytes(b"unchanged")
            exe = q.build.digest(program)
            binaries = ({k: program for k in (q.BASE, q.OTHER, q.SAME)},
                        {k: dict(executable=exe, revision=v) for k, v in q.VERSIONS.items()})
            case = q.cases.Case("chord", 48000, 512, 8, 32)

            def simulate(program, w, case, data, trace):
                import struct
                samples = [(16, 30)] * case.blocks
                empty = [(1, 3)] * q.stats.EMPTY
                vals = samples+empty
                trace.write(b"".join(struct.pack("<QQ", a, b) for a, b in vals))
                return (dict(hz=1000000, msvc=1, peak=.5, empty=empty, thread_id=8, cpu100=100, backend=w,
                             init_ticks=1, loop_ticks=1500, playback=[0, 0, 0], done=[1, 2, 3, 4]), samples, bytes(179))

            with (patch.object(q, "binaries", return_value=binaries),
                  patch.object(q, "profiles", return_value={"held": case}),
                  patch.dict(q.PAIRS, short=4), patch.object(q.run, "execute", side_effect=simulate)):
                a, b, out = (base/name for name in ("first", "second", "result"))
                q.record(a, "short")
                original = report.batch(a, "short")
                r.repeat("short", a, b)
                self.assertEqual(old, q.SEEDS)
                self.assertEqual(prior, q.harness())
                self.assertEqual(original, report.batch(a, "short"))
                r.repeat("short", a, b, out)
                current = json.loads(out.read_bytes())
                self.assertEqual(current["plan"]["seed"], 3943)
                self.assertEqual(current["calls"], original["calls"])
                self.assertEqual(r.replay_signals(b), r.replay_signals(a))
                with self.assertRaises(ValueError):
                    q.replay(b)
                (a/"samples.bin").write_bytes(b"x")
                with self.assertRaises(ValueError):
                    r.repeat("short", a, b, base/"bad")
        self.assertEqual(old, q.SEEDS)
        self.assertEqual(prior, q.harness())


if __name__ == "__main__":
    unittest.main()
