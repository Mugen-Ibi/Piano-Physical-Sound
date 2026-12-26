"""A05P/R32. Check the coefficient ledger, variants and audio comparisons."""
import csv
import io
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from research.parameters import inventory
from research.framework import variant
from research.experiments import trim, trim_metrics as metrics


class Inventory(unittest.TestCase):
    def test_every_source_registered(self):
        groups, quantities = inventory.catalog()
        output = io.StringIO()
        scan = inventory.scan(ROOT / "engine", groups, output)
        rows = list(csv.DictReader(io.StringIO(output.getvalue()), delimiter="\t"))
        self.assertEqual(len(rows), scan["total"])
        self.assertEqual(scan["files"]["acoustics/board.inc"]["values"], 4 * 12288)
        self.assertIn("beta", quantities)
        self.assertIn("modalMass", quantities)
        self.assertIn("stiffnessN", quantities)
        self.assertIn("contact", scan["literal_occurrences"])
        self.assertFalse(any("include " in r["expression"] for r in rows))
        self.assertTrue(set(groups) >= {r["family"] for r in rows})

    def test_no_silent_coverage_gaps(self):
        for anchors in [[("a", "line")], [("a", "^"), ("b", "line")],
                        [("a", "^"), ("b", "missing")]]:
            with self.assertRaises(ValueError):
                inventory.regions(["", "line", "line"], anchors)
        self.assertEqual(inventory.regions(["", "line"], [("a", "^"), ("b", "line")]),
                         {1: "a", 2: "b"})

    def test_domain(self):
        self.assertTrue(inventory.allowed(.5, "0.5..1.5"))
        self.assertTrue(inventory.allowed(-.5, ">-1"))
        for x in (-1., math.nan, math.inf, -math.inf):
            self.assertFalse(inventory.allowed(x, ">=0"))
            self.assertFalse(inventory.allowed(x, "0..1"))
        with self.assertRaises(ValueError):
            inventory.allowed(0., "1..-1")
        with self.assertRaises(ValueError):
            inventory.allowed(0., "unknown")

    def test_order_and_coverage(self):
        _, q = inventory.catalog()
        def analyze(lines):
            return inventory.summary("scale", csv.DictReader(io.StringIO("key,mass\n"+lines)), q)
        rows = "".join(f"{k},0.01\n" for k in range(21, 109))
        self.assertEqual(analyze(rows)["rows"], 88)
        for invalid in (rows.replace("75,0.01\n", ""), rows.replace("79,", "80,"),
                        rows.replace("21,0.01", "21,nan"), rows.replace("30,", "30,3,")):
            with self.assertRaises(ValueError):
                analyze(invalid)


class Variants(unittest.TestCase):
    def test_no_guessing_anchors(self):
        edit = variant.Edit("test", "one", "two")
        self.assertEqual(edit.apply("one"), "two")
        for txt in ["two", "one one"]:
            with self.assertRaises(ValueError):
                edit.apply(txt)

    def test_edits_keep_unrelated_material(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            file = root/"params.h"
            file.write_text("first\nsecond\n", encoding="utf8")
            result = variant.patch(root, [variant.Edit("params.h", "second", "third")])
            self.assertIn("+third\n", result)
            self.assertEqual(file.read_text(encoding="utf8"), "first\nthird\n")
            with self.assertRaises(ValueError):
                variant.patch(root, [variant.Edit("../outside.h", "first", "fourth")])

    def test_combined_knots(self):
        for name in ("simple", "log"):
            text = trim.edits(name)[1].after
            actual = trim.knots(text)
            if name == "log":
                actual = [2 ** x for x in actual]
            controls = [a * b * 2 ** (c / 6.0206)
                        for a, b, c in zip(*map(trim.knots, [trim.BASE, trim.M, trim.V]), strict=True)]
            self.assertEqual(len(controls), 9)
            for x, y in zip(actual, controls, strict=True):
                self.assertAlmostEqual(x, y, places=8)

    def test_groups_share_only_control_gain(self):
        def pair(a, b):
            return tuple(dict(delta={"level": x}) for x in [a, b])
        rows = {(91, 42): pair(10., 10.), (92, 42): pair(11., 10.), (93, 42): pair(10., 10.),
                (92, 67): pair(15., 15.)}
        local = metrics.neighbor(rows, True)
        self.assertEqual(local["n"], 1)
        self.assertEqual(local["change"], -1.)
        self.assertEqual(metrics.span(rows)["change"], 1.)
        self.assertEqual(metrics.levels(rows[92, 42], gain=10.), (1., 0.))
        self.assertIsNone(metrics.neighbor({(90, 1): pair(1., 1.)}, False))

    def test_deterministic_tie_break(self):
        same = dict(results={name: {"p": {"full": {"level": {"change": -.5}}}} for name in ("log", "simple")})
        self.assertEqual(metrics.selected(same), "simple")


if __name__ == "__main__":
    unittest.main()
