"""No corpus files required. Check window placement and known level changes."""
import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import carry


def sample(ms):
    return round(ms * carry.RATE / 1000)


def notes(*events):
    return [(sample(a), sample(b), key) for a, b, key in events]


class CarryTest(unittest.TestCase):
    def test_overlaps_and_staccato(self):
        seq = notes((0, 200, 60), (50, 250, 67), (250, 300, 60),
                    (360, 550, 66), (380, 450, 72), (551, 700, 61), (960, 1000, 62))
        self.assertEqual(list(carry.windows(seq)), [
            ("short", sample(260), sample(320), sample(30)),
            ("long", sample(610), sample(870), sample(80)),
        ])
        # A second strike on the same key truncates the previous note.
        seq = notes((0, 480, 64), (100, 200, 64), (400, 500, 64))
        self.assertEqual(list(carry.windows(seq)),
                         [("long", sample(110), sample(310), sample(80))])

    def test_bass_guard_and_upper_voice(self):
        seq = notes((0, 200, 40), (0, 1200, 55), (450, 480, 54))
        self.assertEqual(list(carry.windows(seq)), [])
        # 250 ms to the next low-register note covers the first window only.
        self.assertEqual(list(carry.windows(seq, bass=True)),
                         [("bass_120_220_ms", sample(90), sample(320), sample(100))])
        seq = notes((11600, 11900, 38))
        self.assertEqual(list(carry.windows(seq, bass=True)), [])

    def test_antiphase_and_reference_gate(self):
        seq = notes((0, 200, 40), (700, 800, 40))
        t = np.arange(carry.RATE) / carry.RATE
        low = np.sin(2 * np.pi * 100 * t)
        high = np.sin(2 * np.pi * 3200 * t)
        ref = np.column_stack([low, -low])
        model = ref * .3 + high[:, None] * .2
        ref[sample(200):] *= .5
        model[sample(200):] *= .25
        report = carry.summarize(carry.compare(seq, ref, model))
        for row in (report["long"]["25-12800"], report["bass_120_220_ms"]["25-180"],
                    report["bass_370_470_ms"]["25-180"]):
            self.assertEqual(row["count"], 1)
            self.assertAlmostEqual(row["reference_mean"], -6.0206, places=3)
            self.assertAlmostEqual(row["model_mean"], -12.0412, places=3)
            self.assertAlmostEqual(row["bias"], -6.0206, places=3)
        self.assertEqual(report["long"]["1000-4000"], {"count": 0})
        with self.assertRaises(ValueError):
            carry.compare(seq, ref, 0 * model)

    def test_annotations(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "clip.csv"
            header = "Start;End;Pitch;Velocity;Instrument\n"
            path.write_text(header + "11.6;12.2;60;80;Piano\n", encoding="utf-8")
            self.assertEqual(carry.annotations(path), notes((11600, 12000, 60)))
            for bad in ("", "0;nan;60;80;Piano", "0;1;60;0;Piano", "0;1;60;80;Harp"):
                path.write_text(header + bad, encoding="utf-8")
                with self.assertRaises(ValueError):
                    carry.annotations(path)

    def test_split_and_new_output_only(self):
        seq = notes((0, 200, 67), (500, 700, 67))
        x = np.random.default_rng(10).normal(size=(carry.RATE, 2))
        with TemporaryDirectory() as folder, patch.object(carry, "annotations", return_value=seq), \
                patch.object(carry, "read_audio", return_value=x) as clips:
            dest = Path(folder) / "out.json"
            for split, ids in carry.SPLITS.items():
                clips.reset_mock()
                summary = carry.measure(split, Path("ref"), Path("music"))
                opened = [c.args[0].name for c in clips.call_args_list]
                self.assertEqual(opened, [f for i in ids for f in (f"{i}.wav", f"{i}-candidate.wav")])
                self.assertEqual(summary["summary"]["long"]["25-12800"]["mae"], 0)
            args = ["carry", "--ref", "ref", "--music", "music", "--split", "dev", "--out", str(dest)]
            with patch.object(sys, "argv", args), contextlib.redirect_stdout(io.StringIO()):
                carry.main()
                self.assertEqual(json.loads(dest.read_text(encoding="utf-8"))["split"], "dev")
                dest.write_bytes(b"protected")
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    carry.main()
                self.assertEqual(dest.read_bytes(), b"protected")


if __name__ == "__main__":
    unittest.main()
