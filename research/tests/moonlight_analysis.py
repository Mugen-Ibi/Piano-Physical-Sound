"""Check the isolated controls and audio arithmetic used for Op. 27/2."""
from pathlib import Path
import sys
import tempfile
import unittest
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/tools"))
import decay_grid
import moonlight_review as review


class MoonlightTest(unittest.TestCase):
    def test_windows(self):
        # The second ending follows 65 bars plus the 63-bar repeat.
        self.assertEqual([review.beat(m) for m in (1, 65, 66, 103, 188, 189, 191, 202)],
                         [0, 256, 512, 660, 1000, 1016, 1024, 1068])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sign.wav"
            with wave.open(str(path), "wb") as f:
                f.setparams((2, 3, review.RATE, 0, "NONE", "not compressed"))
                f.writeframes(b"".join(x.to_bytes(3, "little", signed=True)
                                       for x in [0, 0, -8388608, 8388607, -1, 1]))
            r = review.RATE
            np.testing.assert_array_equal(review.read(path, 1/r, 3/r) * 2**23,
                                          [[-8388608, 8388607], [-1, 1]])
            with self.assertRaises(ValueError):
                review.read(path, 1/r, 4/r)
        # Anti-phase channels must not cancel in energy measurements.
        x = np.sin(2*np.pi*2000*np.arange(r//10)/r)
        f, w = review.spectrum(np.column_stack((x, -x)))
        self.assertAlmostEqual(w.sum(), 1)
        self.assertEqual(f[w.argmax()], 2000)

    def test_control_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / "control.piano"
            path.write_text("piano 1\ntempo 1:1 120\nsweep pedal 1:1 1:2 0 75\nsoft 1:1 50\n"
                            "n 241:1 E5 1 103 cantus 2 1\nn 241:1 G2 1 103 bass 0 1\n"
                            "n 251:1 A5 0.1 90 ornament 3 1\nn 251:1.1 B5 0.1 82 ornament -1 1\n"
                            "end 268:1\n", encoding="utf-8")
            source = review.Take(path)

            def control(key):
                return source.control(root / (key + ".piano"), key)

            self.assertEqual(control("line").written + control("rest").written, source.written)
            for remove, keep in (("soft", "pedal"), ("pedal", "soft")):
                take = control(remove)
                self.assertEqual(take.lines, [s for s in source.lines if remove not in s])
                self.assertTrue(any(keep in s for s in take.lines))
            for key, velocities, shifts in [
                    ("lighter", [95, 103, 90, 82], [2, 0, 3, -1]),
                    ("rebalance", [103, 103, 85, 87], [2, 0, 3, -1]),
                    ("even", [103, 103, 90, 82], [2, 0, 0, 0])]:
                take = control(key)
                self.assertEqual(take.written, source.written)
                self.assertEqual([take.velocity(n) for n in take.notes], velocities)
                self.assertEqual([n.shift for n in take.notes], shifts)

    def test_damper_grid(self):
        cases = np.array([[k, 62, 56, 0] for k in decay_grid.KEYS])
        levels = np.full((len(cases), 2, len(decay_grid.WINDOWS)), -55.)
        levels[0, 1, 0] -= 1
        levels[-1, 1, 0] += 2
        report = decay_grid.summarize(cases, levels)
        self.assertEqual(report["largest_change"]["attack"]["key"], 108)
        self.assertEqual(report["largest_change"]["attack"]["dbfs"], [-55, -53])
        self.assertEqual(report["groups"]["all"]["attack"],
                         [round(1/len(cases), 4), round(3/len(cases), 4), 2])


if __name__ == "__main__":
    unittest.main()
