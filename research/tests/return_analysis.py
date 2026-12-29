"""Synthetic release diagnostics, with no reference recordings or audio device."""
import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import return_modes as rm


class ReleaseTest(unittest.TestCase):
    def test_peak_normalization_and_alignment(self):
        for rate in (44100, 48000, 96000):
            with self.subTest(rate=rate):
                t = np.arange(2 * rate) / rate
                string = np.sin(2 * np.pi * 440 * t) * (t >= .1)
                # The A4 key-up is 700 ms after onset. Add a 120 Hz packet
                # with its largest 50 ms window centred a further 125 ms on.
                delta = t - .925
                shape = np.cos(np.pi * np.clip(delta, -.1, .1) / .2)**2
                packet = .05 * shape * np.sin(2 * np.pi * 120 * delta)
                x = string + packet
                stereo = np.column_stack((x, x))
                rendered = rm.pulse((rate, stereo), "A4", reference=False)
                delayed = np.pad(x, (rate // 4, 0))
                observed = rm.pulse((rate, delayed * .28), "A4", reference=True)
                self.assertEqual(rendered["peak_ms"], 125)
                self.assertAlmostEqual(rendered["peak_db"], -26.45, delta=.15)
                self.assertLess(rendered["late_db"], -70.)
                for key in ("peak_db", "post_db", "peak_ms"):
                    self.assertAlmostEqual(observed[key], rendered[key], delta=.1)
                cancelled = np.column_stack((x, string - packet))
                mono = rm.pulse((rate, cancelled), "A4", reference=False)
                self.assertLess(mono["peak_db"], -80.)

    def test_invalid_audio(self):
        x = np.zeros((96000, 2))
        for signal in (x, x[:, 0], x * np.nan, x[:960], x + [-1, 1]):
            with self.assertRaises(ValueError):
                rm.pulse((48000, signal), "A4", reference=False)
        for clip in (x, np.zeros((rm.ensemble.RATE * rm.ensemble.SECONDS, 2))):
            with self.assertRaises(ValueError):
                list(rm.passage(clip, [(1., True, True)]))

    def test_release_selection(self):
        # An undamped pitch and a recent bass tone should not be counted.
        notes = [(.1, .2, 55), (.20, .60, 54), (.55, .85, 75),
                 (.72, 1., 55), (.85, 1., 88), (.92, 1.005, 68),
                 (1.1, 1.3, 89), (1.5, 1.9, 66), (11.5, 11.9, 63)]
        self.assertEqual(list(rm.releases(notes)), [(1., False, False), (1.9, True, True)])
        self.assertEqual(list(rm.releases(reversed(notes))), list(rm.releases(notes)))
        self.assertEqual(list(rm.releases([])), [])
        for event in ((1., 1., 60), (0., np.nan, 62), (0., 1., 20)):
            with self.assertRaises(ValueError):
                list(rm.releases([event]))

    def test_absolute_relative_and_rise(self):
        rate = rm.ensemble.RATE
        t = np.arange(rate * rm.ensemble.SECONDS) / rate
        # The odd channel component must survive the stereo power average.
        x = np.where(t < 2., .125, .25) * np.sin(2 * np.pi * 100 * t)
        clip = np.column_stack((x, -x))
        a, = rm.passage(clip, [(2., True, True)])
        b, = rm.passage(clip * .5, [(2., True, True)])
        self.assertAlmostEqual(a["80_160_dbfs"], 10 * np.log10(.25**2 / 2), delta=.1)
        self.assertAlmostEqual(a["80_160_rise_db"], 20 * np.log10(2), delta=.1)
        self.assertAlmostEqual(b["80_160_dbfs"], a["80_160_dbfs"] - 20 * np.log10(2), places=5)
        self.assertAlmostEqual(b["80_160_db"], a["80_160_db"], places=5)
        self.assertAlmostEqual(a["80_160_db"], 10 * np.log10(12 / (10 + 2 * .25)), delta=.1)
        self.assertLess(a["35_73_dbfs"], -65)

    def test_fail_closed_before_loading_another_split(self):
        with TemporaryDirectory() as folder, patch.object(rm.ensemble, "sha256") as digest:
            root = Path(folder)
            report = dict(split="dev", analysis_rate=rm.ensemble.RATE, seconds=rm.ensemble.SECONDS,
                          details=[dict(id=n) for n in rm.ensemble.SPLITS["dev"]])
            file = root / "pcd.json"
            file.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Mismatched"):
                rm.measure(root, root, "holdout")
            with self.assertRaisesRegex(ValueError, "development"):
                rm.measure(root, root, "holdout", aalto_ref=root)
            report["details"][-1]["id"] = report["details"][0]["id"]
            file.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Mismatched"):
                rm.measure(root, root, "dev")
            digest.assert_not_called()

    def test_hash_mismatch(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            details = [dict(id=n, wav_sha256="invalid") for n in rm.ensemble.SPLITS["dev"]]
            report = dict(split="dev", analysis_rate=rm.ensemble.RATE, seconds=rm.ensemble.SECONDS,
                          details=details)
            (root / "pcd.json").write_text(json.dumps(report), encoding="utf-8")
            (root / f"{details[0]['id']}.wav").write_bytes(b"wrong file")
            with self.assertRaisesRegex(ValueError, "same ensemble run"):
                rm.music(root, root, "dev")
            (root / "G2_np_pp_fp.wav").write_bytes(b"wrong file")
            with self.assertRaisesRegex(ValueError, "Unexpected recording"):
                rm.dampers.takes(root, "G2")

    def test_synthetic_hall_report(self):
        with TemporaryDirectory() as folder, patch.dict(rm.ensemble.SPLITS, dev=(101,)):
            root = Path(folder)
            fs = rm.ensemble.RATE
            t = np.arange(fs * rm.ensemble.SECONDS) / fs
            y = np.rint(8000 * np.cos(2 * np.pi * 100 * t)).astype(np.int16)
            ref = root / "101.wav"
            clip = np.column_stack((y, -y))
            wavfile.write(ref, fs, clip)
            for suffix, room, gain in (("", 100, 1), ("200", 200, 2)):
                saved = root / f"music{suffix}"
                saved.mkdir()
                score = saved / "101.piano"
                score.write_text("piano 1\ntempo 0 60\nn 1 72 1 90\nend 12\n", encoding="ascii")
                path = saved / "101-candidate.wav"
                wavfile.write(path, fs, clip * gain)
                row = dict(id=101, notes=1, score_sha256=rm.ensemble.sha256(score),
                           wav_sha256=rm.ensemble.sha256(ref), candidate=dict(wav_sha256=rm.ensemble.sha256(path)))
                report = dict(split="dev", analysis_rate=fs, seconds=rm.ensemble.SECONDS,
                              candidate_room_percent=room, engines=dict(candidate=dict(sha256="test")),
                              details=[row])
                (root / f"pcd{suffix}.json").write_text(json.dumps(report), encoding="utf-8")
            out = rm.measure(root, root, "dev", hall=True)
            self.assertEqual(out["pcd"]["releases_by_excerpt"], {101: 1})
            self.assertEqual(out["pcd"]["summary"]["all"]["80_160_dbfs"]["mae"], 0)
            hall = out["hall"]["summary"]["no_next_onset"]
            self.assertEqual(hall["80_160_db"]["mae"], 0)
            self.assertAlmostEqual(hall["80_160_dbfs"]["bias"], 20*np.log10(2), places=4)
            path.write_bytes(b"stale")
            with self.assertRaisesRegex(ValueError, "same ensemble run"):
                rm.music(root, root, "dev", hall=True)

    def test_required_split_and_no_overwrite(self):
        with TemporaryDirectory() as folder, patch.object(rm, "measure") as run:
            dest = Path(folder) / "existing.json"
            dest.write_bytes(b"untouched")
            argv = ["return_modes", folder, "--pcd", folder, "--out", str(dest)]
            for args in (argv, argv + ["--split", "dev"]):
                with patch.object(sys, "argv", args), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit):
                        rm.main()
            run.assert_not_called()
            self.assertEqual(dest.read_bytes(), b"untouched")


if __name__ == "__main__":
    unittest.main()
