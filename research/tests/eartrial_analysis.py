"""Regression tests using generated non-musical signals and scripted choices only."""
import argparse
import csv
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import eartrial as e


class EarTrial(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.rng = np.random.default_rng(25)
        self.run_dir = self.root/"run"
        self.manifest = self.root/"pairs.csv"
        self.args = argparse.Namespace(folder=self.run_dir, manifest=self.manifest,
                                       screen_dir=None, registration=None, ledger=None, repeats=4, stereo=False,
                                       controls=None, **{k: e.FORMAT[k] for k in ["rate", "mono", "seconds"]})

    def save(self, path, data):
        with path.open("w", encoding="utf-8", newline="") as fp:
            writer = csv.DictWriter(fp, list(data[0]))
            writer.writeheader()
            writer.writerows(data)

    def pilot(self):
        for name, rate in [("original", 44100), ("candidate", 48000)]:
            data = self.rng.normal(0, .01, rate * 3).astype("float32")
            wavfile.write(self.root/(name+".wav"), rate, data)
        self.save(self.manifest, [dict(unit="u", stratum="d", real="original.wav",
                                       synth="candidate.wav", synth_start=".1")])
        e.prepare(self.args)

    def responses(self, folder, batch=False):
        data = e.rows(folder/"responses.csv", e.FIELDS)
        trials = e.read_json(folder/"private/key.json")["trials"]
        for r in data:
            r.update(session="batch" if batch else folder.name+r["trial"],
                     choice=trials[r["trial"]]["correct"], comment="合成テスト, 乱数")
        self.save(folder/"responses.csv", data)
        return data

    def test_pilot_format_and_batch(self):
        self.pilot()
        self.assertEqual(sorted(p.name for p in (self.run_dir/"public").iterdir()),
                         ["001.wav", "002.wav", "003.wav"])
        for path in (self.run_dir/"public").glob("*.wav"):
            rate, x = wavfile.read(path)
            self.assertEqual(rate, 48000)
            self.assertEqual(x.shape, (264000, 2))
            self.assertEqual(x.dtype, np.int16)
            self.assertEqual(path.stat().st_size, 44 + x.nbytes)
            self.assertEqual(np.max(np.abs(x)), 30000)
            self.assertFalse(x[120000:-120000].any())
            rms_a, rms_b = [np.sqrt(np.mean(y.astype(float)**2)) for y in (x[:120000], x[-120000:])]
            self.assertAlmostEqual(rms_a/rms_b, 1., places=4)
        self.responses(self.run_dir, batch=True)
        out = e.score(self.args)
        self.assertEqual(out["decision"], "pilot_only")
        self.assertEqual(out["sessions"], 1)
        self.assertEqual(out["observed"]["hits"], 1)
        self.assertEqual(out["positive"]["hits"], 2)
        with self.assertRaises(FileExistsError):
            e.prepare(self.args)

    def test_reject_mixed_runs_and_incomplete_answers(self):
        self.pilot()
        path = self.run_dir/"responses.csv"
        data = self.responses(self.run_dir)
        for bad in (data[:-1], [*data, data[-1]], [dict(data[0], run="other"), *data[1:]],
                    [dict(data[0], session=""), *data[1:]], [dict(data[0], choice="INVALID"), *data[1:]]):
            self.save(path, bad)
            with self.assertRaises(ValueError):
                e.score(self.args)

    def test_tampering(self):
        self.pilot()
        self.responses(self.run_dir)
        path = self.run_dir/"public/001.wav"
        old = path.read_bytes()
        path.write_bytes(old+b"x")
        with self.assertRaisesRegex(ValueError, "audio changed"):
            e.score(self.args)
        path.write_bytes(old)
        key = self.run_dir/"private/key.json"
        key.write_bytes(key.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError, "key changed"):
            e.score(self.args)

    def test_bad_audio(self):
        path = self.root/"x.wav"
        for samples in [np.ones(120000), np.zeros(120000), np.full(120000, np.nan), np.ones(119999)]:
            wavfile.write(path, 48000, samples)
            with self.assertRaises(ValueError):
                e.normalized(e.read_clip(path, 0, e.FORMAT)[0], e.FORMAT)
        x = np.ones((120000, 2))
        with self.assertRaisesRegex(ValueError, "identical"):
            e.encode(path, x, x, e.FORMAT)

    def test_screen_diagnostic_only(self):
        self.args.stereo = True
        self.args.repeats = 1
        e.screen(self.args)
        self.responses(self.run_dir, batch=True)
        out = e.score(self.args)
        self.assertEqual(out["decision"], "screen_only")
        self.assertEqual(set(out["strata"]), set(e.QUESTIONS))
        self.assertNotIn("screen_threshold_met", out)
        with self.assertRaisesRegex(ValueError, "pilot screen"):
            e.screen_evidence(self.run_dir, {})
        path = self.run_dir/"public/questions.csv"
        path.write_bytes(path.read_bytes()+b" ")
        with self.assertRaisesRegex(ValueError, "questions changed"):
            e.score(self.args)

    def test_plan_and_boundaries(self):
        plan = e.plan()
        self.assertEqual(plan["primary_hits"], [321, 399])
        for k in [320, 321, 399, 400]:
            self.assertEqual(e.primary(k, 720)["inside"], k in (321, 399))
        self.assertAlmostEqual(plan["full_power_lower"], .9213439745393914)
        self.assertLess(plan["screen_chance_pass"], .003)
        self.assertLess(plan["positive_chance_pass"], .001)
        self.assertEqual(e.N+e.POS["n"]+len(e.SCREEN["tasks"])*e.SCREEN["repeats"], 760)

    def test_cancellation_and_controls(self):
        even = [(s, i < 8) for s in e.CELLS for i in range(16)]
        choices = ["A", "B"] * 360
        controls = [True]*20 + [False]*4
        self.assertEqual(e.confirmatory(even, controls, choices)["failures"], [])
        controls[0] = False
        self.assertEqual(e.confirmatory(even, controls, choices)["failures"], ["positive"])
        biased = [(s, i < (14 if s.startswith("single-") else 2 if s.startswith("poly-") else 8))
                  for s in e.CELLS for i in range(16)]
        out = e.confirmatory(biased, controls, ["A"]*720)
        self.assertTrue(out["primary"]["inside"])
        self.assertIn("family/single", out["failures"])
        self.assertIn("family/poly", out["failures"])
        self.assertIn("choice_A/all", out["failures"])
        self.assertEqual(out["decision"], "inconclusive")

    def test_registered_workflow(self):
        # Keep all 760 sessions and counts. Use tiny fixtures for the file I/O integration test.
        with patch.dict(e.FORMAT, seconds=.10, gap=.005):
            self.args.seconds = .10
            data = []
            for i, s in enumerate([*e.CELLS]*16 + ["check"]*24):
                paths = [f"r{i}.wav", f"s{i}.wav"]
                for p in paths:
                    wavfile.write(self.root/p, 48000, self.rng.integers(-1000, 1000, (4800, 2), dtype=np.int16))
                data.append(dict(unit=str(i), group=str(i), split="unseen", stratum=s,
                                 kind="positive" if s == "check" else "target", real=paths[0], synth=paths[1],
                                 real_sha256=e.digest(self.root/paths[0]), synth_sha256=e.digest(self.root/paths[1])))
            self.save(self.manifest, data)
            self.args.ledger = self.root/"exclusions.csv"
            self.save(self.args.ledger, [dict(group="pilot", sha256="b"*64)])
            reg = dict(listener=e.D["listener"], attempt=1, design=e.digest(e.DESIGN),
                       tool=e.digest(Path(e.__file__)), manifest=e.digest(self.manifest),
                       candidate="a"*64, exclusion_ledger=e.digest(self.args.ledger), custody_plan="c"*64)
            self.args.registration = self.root/"reg.json"
            e.write_json(self.args.registration, reg)
            self.args.folder = self.root/"screen"
            # Override duration validation for this private tiny fixture only.
            with patch.object(e, "format_for", return_value=e.FORMAT):
                e.screen(self.args)
                self.responses(self.args.folder, batch=True)
                with self.assertRaisesRegex(ValueError, "isolated"):
                    e.screen_evidence(self.args.folder, reg)
                self.responses(self.args.folder)
                self.args.screen_dir = self.args.folder
                self.args.folder = self.run_dir
                e.prepare(self.args)
            self.responses(self.run_dir, batch=True)
            with self.assertRaisesRegex(ValueError, "session reuse"):
                e.score(self.args)
            self.responses(self.run_dir)
            out = e.score(self.args)
            self.assertEqual(out["observed"]["hits"], 720)
            self.assertEqual(out["positive"]["hits"], 24)
            self.assertEqual(out["decision"], "inconclusive")
            self.assertIn("primary", out["failures"])
            self.save(self.manifest, [dict(data[0], group=data[1]["group"]), *data[1:]])
            with self.assertRaisesRegex(ValueError, "reused group"):
                e.manifest_entries(self.manifest, True, self.args.ledger)
            self.save(self.manifest, [dict(data[0], split="pilot"), *data[1:]])
            with self.assertRaisesRegex(ValueError, "held-out"):
                e.manifest_entries(self.manifest, True, self.args.ledger)
            for field, value in [("group", "Pilot"), ("real_sha256", "b"*64)]:
                self.save(self.manifest, [dict(data[0], **{field: value}), *data[1:]])
                with self.assertRaisesRegex(ValueError, "excluded"):
                    e.manifest_entries(self.manifest, True, self.args.ledger)


if __name__ == "__main__":
    unittest.main()
