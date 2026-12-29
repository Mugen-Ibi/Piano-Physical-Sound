"""Exact replicas use independent records, even for identical WAVs."""
import json
from pathlib import Path
import tempfile
import unittest

from research import reproduce
from research.framework import provenance as ledger


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.folder = Path(self.scratch.name)
        self.source = self.folder/"source"
        self.replica = self.folder/"replica"

    def write(self, group, *, name="T1", gain=1.0, wave="a", score=2.0, revision="trunk",
              take="piano", study="field", workers=1, metric="m", split="dev", seed=11):
        entry = group/name
        entry.mkdir(parents=True)
        engine = "b"*64 if group == self.source else "f"*64
        variant = dict(source=dict(commit=revision), finish_sha256=engine, changes=[], patch_sha256="d"*64)
        render = dict(api=1, parameters=dict(gain=gain))
        settings = dict(study=study, variant=variant, rendering=render, workers=workers, metric=metric,
                        split=split, method="memory", seed=seed)
        ledger.write_new(entry/"start.json", dict(experiment=name, settings=settings, binary=dict(sha256=engine)))
        data = dict(engine=engine, version=1, split=split, render=render)
        if study == "paired":
            model = [dict(sha256="e"*64), dict(sha256=wave*64)]
            data["reports"] = {"76": dict(rows=[dict(source=take, model=model)])}
        else:
            data["rows"] = [dict(source=take, synth=wave*64, error=score)]
        ledger.write_new(entry/"report.json", data)
        ledger.write_new(entry/"finish.json", dict(start_sha256=ledger.digest(entry/"start.json"),
                         output_sha256=ledger.digest(entry/"report.json"), status="measured", output="report.json"))

    def test_same_wave_and_science_new_trace(self):
        for group in (self.source, self.replica):
            for i, study in enumerate(("paired", "ensemble", "maps", "field")):
                self.write(group, name=f"E{i}", study=study, workers=2 if group == self.replica else 1)
        locked = reproduce.collect(["E0", "E1", "E2", "E3"], self.source)
        candidate = reproduce.confirm(locked, self.replica)
        self.assertTrue(candidate["reproduced"])
        self.assertEqual(candidate["reference"], reproduce.canonical(locked))
        self.assertEqual(sum(x["scope"]["outputs"] for x in candidate["records"].values()), 5)
        with self.assertRaisesRegex(ValueError, "Reused"):
            reproduce.confirm(locked, self.source)

    def test_control_audio_reference_and_metric(self):
        self.write(self.source)
        locked = reproduce.collect(["T1"], self.source)
        for k, v in dict(gain=.9, wave="c", score=2.1, revision="new", take="violin",
                         metric="other", split="check", seed=13).items():
            with self.subTest(change=k), self.assertRaisesRegex(ValueError, "disagrees"):
                self.write(self.replica/k, **{k: v})
                reproduce.confirm(locked, self.replica/k)

    def test_empty_or_missing_hash(self):
        self.write(self.source, wave="z")
        for records in ([], ["T1", "T1"], ["T1"]):
            with self.assertRaises(ValueError):
                reproduce.collect(records, self.source)
        with self.assertRaises(ValueError):
            reproduce.canonical(dict(n=float("nan")))

    def test_edit_invalidates_before_replication(self):
        self.write(self.source)
        file = self.source/"T1/report.json"
        result = json.loads(file.read_bytes())
        result["rows"][0]["error"] = 0
        file.write_text(json.dumps(result))
        with self.assertRaisesRegex(ValueError, "Changed output"):
            reproduce.collect(["T1"], self.source)


if __name__ == "__main__":
    unittest.main()
