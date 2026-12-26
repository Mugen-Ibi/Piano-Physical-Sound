"""Reject comparisons with different recordings, masks, schedules or split usage."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from research import compare, verify
from research.experiments import trim_review
from research.framework import provenance as ledger


def design():
    return dict(split="dev", version=1, seconds=12, analysis_rate=44100, window=4410, hop=882,
                band_edges_hz=[25, 50], band_floor_db=-50, gate_db=-35)


def performance(*ids):
    return dict(**design(), rows=[dict(id=i, notes=2, clipped_overlaps=0, active_frames=10,
                frames=30, wav_sha256="w", csv_sha256="c", score_sha256="s", reference={"r": 2},
                synth="a"*64, candidate=dict(errors={"error": 3.0})) for i in ids])


class ComparisonTests(unittest.TestCase):
    def test_pair_and_gate(self):
        before = performance(5, 18, 27, 32, 73)
        after = deepcopy(before)
        after["rows"][0]["candidate"]["errors"]["error"] = 2.
        result = compare.passages(before, after)
        self.assertAlmostEqual(result["summary"]["error"]["candidate_minus_baseline"], -.2)
        for key in ("csv_sha256", "wav_sha256", "id", "active_frames", "score_sha256"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                changed = deepcopy(after)
                changed["rows"][1][key] = None
                compare.passages(before, changed)
        with self.assertRaises(ValueError):
            compare.passages(performance(5, 5), performance(5, 5))

    def test_old_writer_evidence(self):
        a = performance(5)
        a["engine"] = "e"
        r = deepcopy(a["rows"][0])
        r["candidate"]["wav_sha256"] = r.pop("synth")
        old = dict(**design(), engines={"candidate": {"sha256": "f"}}, details=[r])
        with tempfile.TemporaryDirectory() as tmp:
            p, q = Path(tmp)/"legacy", Path(tmp)/"recent"
            p.write_text(json.dumps(old))
            q.write_text(json.dumps(a))
            self.assertEqual(verify.old_ensemble(p, q)["ids"], [5])
            old["details"][0]["candidate"]["wav_sha256"] = "z"*64
            p.write_text(json.dumps(old))
            with self.assertRaises(ValueError):
                verify.old_ensemble(p, q)

    def test_pedal_masks_and_velocity(self):
        g = dict(keys=[36], real=[.5], mae=[1.], dry_mae=[2.], wet_mae=[3.])
        data = dict(probes=["off"], version=1, split="dev", bands=[1, 3], broad=[[1, 3]],
                    reports={"76": dict(rows=[dict(key=36, source=compare.paired_pedal.DIGEST[36],
                                                   real=[1, 2], model=[3, 4])],
                                        summary={"110-1110": {"all": g}})})
        with patch.dict(compare.paired_pedal.GROUPS, dev=(36,)):
            other = deepcopy(data)
            other["reports"]["76"]["summary"]["110-1110"]["all"]["mae"] = [.75]
            r = compare.pedals(data, other)["76"]["110-1110"]["all"]
            self.assertEqual(r["mae"]["off"], [1., .75, -.25])
            other["reports"]["76"]["rows"][0]["real"].reverse()
            with self.assertRaises(ValueError):
                compare.pedals(data, other)
            other["reports"] = {"88": data["reports"]["76"]}
            with self.assertRaises(ValueError):
                compare.pedals(data, other)

    def test_trials_are_checked_before_loading_comparator(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            engine = Path(__file__)
            for i, design_key in enumerate(["dev", "check"]):
                settings = dict(study="field", split=design_key, method="cli", rendering={}, metric="f")
                trial = ledger.Trial(f"trial-{i}", engine, settings, root=root)
                out = trial.folder/"result.json"
                ledger.write_new(out, dict(version=1, split=design_key, engine=ledger.digest(engine)))
                trial.close(result=out)
            with self.assertRaisesRegex(ValueError, "Incompatible split"):
                compare.compare("trial-0", "trial-1", root)
            out.write_text("[]")
            with self.assertRaisesRegex(ValueError, "Changed output"):
                compare.load_trial("trial-1", root)

    def test_trim_bounds_use_distinct_keys(self):
        value = {"change": .05}
        region = {"keys": 19, "n": 190, "level": {"change": .2001}}
        data = {"test": dict(full=dict(level=value, mean_erb_mae=value, late=value),
                             regions={"mid": region})}
        self.assertEqual(trim_review.combine_gate(data), [])
        region["keys"] += 1
        self.assertEqual(trim_review.combine_gate(data), [["test", "mid", .2001]])
        region["level"]["change"] = .2
        value["change"] = .05001
        self.assertEqual(len(trim_review.combine_gate(data)), 2)


if __name__ == "__main__":
    unittest.main()
