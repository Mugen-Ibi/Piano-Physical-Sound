"""Regression checks for the synthetic R31 report. Run directly from a source tree."""
import json
import os
import random
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import first_block as fb


class Analysis(unittest.TestCase):
    def test_formal_cross_checks(self):
        archive = fb.ROOT / "research/measurements/rd07/first-block.json"
        if "R31_RESULTS" in os.environ:
            folder = Path(os.environ["R31_RESULTS"])
            formal = {k: json.loads((folder / f"final-{k}.json").read_text(encoding="utf8"))
                      for k in ("full", "bank", "narrow", "matrix", "slices", "proof", "edges")}
        elif archive.exists():
            formal = json.loads(archive.read_text(encoding="utf8"))["formal"]
        else:
            self.skipTest("No archived or replayed R31 data")
        for report in formal.values():
            self.assertEqual(report["source_sha256"], formal["full"]["source_sha256"])

        def index(mode):
            rows = formal[mode]["rows"]
            self.assertCountEqual([tuple(r["case"]) for r in rows], fb.cases())
            return {tuple(r["case"]): r for r in rows}

        full, bank, narrow, matrix, slices = map(index, ("full", "bank", "narrow", "matrix", "slices"))
        proof = formal["proof"]["rows"]
        self.assertEqual(len(proof), 54)
        refs = {(tuple(r["case"]), r["kind"]): r for r in proof}
        edges = formal["edges"]["rows"]
        self.assertCountEqual([(r["rate"], r["kind"], r["partition"]) for r in edges],
                              [(hz, kind, n) for hz in (44100, 48000, 96000)
                               for kind in ("edges", "sse_edges") for n in range(6)])
        for c in fb.cases():
            ref = refs[c, "record"]
            self.assertEqual(ref["trace"], matrix[c]["trace"])
            self.assertEqual(ref["sha256"], matrix[c]["bank_sha256"])
            self.assertEqual(ref["sha256"], bank[c]["sha256"])
            self.assertEqual(ref["sha256"], slices[c]["sha256"])
            self.assertEqual(refs[c, "sse_record"]["sha256"], narrow[c]["sha256"])
            self.assertEqual(refs[c, "full"]["sha256"], full[c]["sha256"])
            self.assertEqual(full[c]["sha256"], matrix[c]["full_sha256"])
            for kind in ("record", "sse_record"):
                self.assertEqual(refs[c, kind]["trace"]["counts"]["tail"]["events"], 0)
            self.assertEqual(len(slices[c]["pairs"]), formal["slices"]["pairs"])
            for pair in slices[c]["pairs"]:
                self.assertEqual(pair["steps"], c[0] * c[1])
                self.assertEqual(pair["impacts"], ref["trace"]["counts"]["first"]["events"])

    def test_design(self):
        self.assertEqual(len(set(fb.cases())), 18)
        self.assertEqual({x[1] for x in fb.cases()}, {32, 64, 192})
        for labels in ("ab", "abcdefg"):
            runs = list(fb.order(labels, 12, random.Random(3101)))
            for a, b in zip(runs[::2], runs[1::2]):
                self.assertCountEqual(a, labels)
                self.assertEqual(a, b[::-1])

    def test_paired_not_ratio_of_medians(self):
        values = dict(base=[dict(cycles=n, late=1) for n in (1, 100, 200)],
                      candidate=[dict(cycles=n, late=0) for n in (2, 90, 180)])
        medians, delta = fb.summary(values)
        self.assertEqual(medians["base"]["late"], 3)
        self.assertNotIn("late", delta)
        self.assertEqual(delta["cycles"], [-10, -10, 45])
        # Same marginal medians, new pairing.
        values["candidate"].reverse()
        self.assertEqual(fb.summary(values)[1]["cycles"][2], 8945)

    def test_factorial_interaction(self):
        readings = dict(full=dict(initial_cycles=1000),
                        split=dict(initial_cycles=1000, press_cycles=100, first_cycles=900, first_bank=800),
                        bank=dict(first_cycles=80))
        readings.update({k: dict(first_cycles=x) for k, x in zip(("00", "01", "10", "11"), (100, 70, 60, 40))})
        m = fb.estimates(readings)
        self.assertEqual(m["interaction_pct"], 10)
        self.assertEqual(m["bank_predict_pct"], 25)
        self.assertEqual(m["bank_solve_pct"], 35)
        self.assertEqual(m["replay_tax_pct"], 25)
        self.assertEqual(sum(m[k + "_pct"] for k in ("press", "predict", "solve", "remainder", "other")), 100)
        readings["split"]["first_bank"] = 901
        with self.assertRaises(ValueError):
            fb.estimates(readings)

    def test_key_order(self):
        a, b, c = [struct.pack("<ffii", v, .5, k, 2) for v, k in ((1, 21), (2, 108), (3, 21))]
        self.assertEqual(fb.grouped_sha(a+b+c), fb.grouped_sha(b+a+c))
        self.assertNotEqual(fb.grouped_sha(a+b+c), fb.grouped_sha(c+b+a))
        with self.assertRaises(ValueError):
            fb.grouped_sha(struct.pack("<ffii", 0, 0, 20, 0))

    def test_free_updates_after_internal_split(self):
        model = """        float midpoint =
        vh -= dt * force / mass;
                a = contact ? step<S, true>
                                         : step<S, false>(loss, field.contact[i], field.upper[i]));
                a = step<S, false, phase>(loss, field.contact[i], field.upper[i]);"""
        result = fb.sliced(model)
        self.assertEqual(result.count("--sampleIn"), 2)
        self.assertEqual(result.count("nextSlice->stamp<3>()"), 2)
        self.assertEqual(result.count("nextSlice->stamp<1>()"), 1)
        with self.assertRaises(ValueError):
            fb.sliced(model.rsplit("\n", 1)[0])

    def test_rotating_stamps(self):
        def stamp(ticks, impact, aux=(1, 1, 1, 1), empty=0):
            return struct.pack("<4Q4Iii", *ticks, *aux, impact, empty)
        calibration = stamp((1, 3, 5, 7), 0, empty=1) * 1024
        rows = (stamp((1, 5, 11, 19), 1) + stamp((7, 0, 0, 17), 0, (3, 0, 0, 3)) +
                stamp((0, 10, 20, 30), 1, (1, 1, 2, 2)))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "stamps"
            path.write_bytes(rows + calibration)
            m = fb.decompose(path, 3)
            self.assertEqual([m[k] for k in ("migrated", "impacts", "predict_ticks", "solve_ticks", "update_ticks")],
                             [1, 2, 2, 4, 14])
            with self.assertRaises(ValueError):
                fb.decompose(path, 4)
            path.write_bytes(stamp((2, 4, 3, 9), 1) + calibration)
            with self.assertRaises(ValueError):
                fb.decompose(path, 1)


if __name__ == "__main__":
    unittest.main()
