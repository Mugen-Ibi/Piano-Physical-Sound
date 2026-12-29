"""Synthetic checks for the R30 benchmark and raw equality verifier."""
from array import array
import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/tools"))
import widebank as wb


class Widebank(unittest.TestCase):
    def test_all_requested_cells_have_steady_observations(self):
        rows = list(wb.scenarios("steady"))
        self.assertEqual(len(rows), len(set(rows)))
        self.assertEqual({(r, frames, keys) for mode, r, frames, keys, _ in rows if mode == "wet"},
                         {(r, frames, keys) for r in (44100, 48000, 96000)
                          for frames in (32, 64, 192) for keys in (8, 32, 64, 88)})
        for kind in ("steady", "repeat", "small", "sse", "pilot", "mini", "followup"):
            for _, rate, size, _, calls in wb.scenarios(kind):
                self.assertGreater(calls - math.ceil(.3 * rate / size), 100)
        self.assertTrue({(96000, frames, keys) for frames in (32, 64, 192)
                         for keys in (8, 32, 64, 88)} <= set(wb.actions()))

    def test_limiter_effect_is_referenced_to_pre_limit_signal(self):
        stats = wb.limit_stats(array("f", [.68, -1, 0, .68, -.75, 0]).tobytes())
        self.assertEqual(stats["samples"], 3)
        self.assertEqual(stats["knee_or_above"], 2)
        self.assertEqual(stats["changed_samples"], 1)
        self.assertAlmostEqual(stats["peak_change_db"], 20 * math.log10(.75), places=5)
        self.assertAlmostEqual(stats["rms_change_db"], 10 * math.log10((.68**2 + .75**2) / (.68**2 + 1)), places=5)

    def test_bank_reordering_and_silent_tail(self):
        def signal(block, nonzero=False):
            samples = [float(i) for i in range(16)] + [0.] * 16
            if nonzero:
                samples[-1] = 1
            data = array("f")
            for i in range(0, 32, block):
                for k in range(4):
                    data.extend(k * x for x in samples[i:i + block])
            return wb.channel_hashes(data.tobytes(), block, 32, 16)

        self.assertEqual(signal(4), signal(8))
        with self.assertRaises(ValueError):
            signal(4, True)

    def test_invalid_limiter_data(self):
        for pair in ([], [1., .9, 1.], [math.nan, .01], [1., math.inf], [1., .999], [0., 0.]):
            with self.assertRaises(ValueError):
                wb.limit_stats(array("f", pair).tobytes())

    def test_reject_moved_instrumentation_point(self):
        for text in ("unchanged", "XX"):
            with self.assertRaises(ValueError):
                wb.replace(text, "X", "probe")

    def test_state_verifier_detects_unheard_or_partition_only_changes(self):
        def binaries(_):
            return {"base": "base", "candidate": "candidate"}

        for fault in ("state", "output", "partition"):
            def run(args):
                exe, _, cap, _, state, output = args
                changed = (exe == "candidate" and fault == "state") or (cap == "7" and fault == "partition")
                Path(state).write_bytes(bytes([int(changed)]))
                Path(output).write_bytes(bytes([int(exe == "candidate" and fault == "output")]) + bytes(383))
                return b"1 12 1 1"

            with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder, patch.object(wb.subprocess, "check_output", run):
                with self.assertRaisesRegex(ValueError, "byte 0"):
                    wb.verify_state(binaries, Path(folder))


if __name__ == "__main__":
    unittest.main()
