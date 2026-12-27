import unittest
from dataclasses import replace

import numpy as np

from research.framework import variant

from .. import recorded_panel as panel
from . import factors as f
from . import study
from .models import ORDER, SUITE, invariant


def example(k, v):
    row = {"id": "fixture", "key": k, "v": v}
    for i, name in enumerate(ORDER):
        design = i & ((1 if 26 < k < 84 else 0) | (2 if k < 55 else 0) | (4 if v < 32 else 0))
        row[name] = {"pcm": str(design)}
    return row, {k: {"hash": row[k]["pcm"]} for k in ("control", "curve")}


class SuiteTest(unittest.TestCase):
    def test_frozen(self):
        self.assertEqual(len({t for _, t in SUITE.treatments}), 8)
        self.assertEqual(SUITE.edits("control"), ())
        self.assertEqual(SUITE.names, ORDER)
        for name in ORDER:
            self.assertEqual(SUITE.design(name)["source"], "343395634626770e59993156249754617a36f763")
        for name in ("noS", "noL", "none"):
            self.assertTrue(all(e.path == "parameters/felt.h" for e in SUITE.edits(name)))
        for name in ("curve", "curve-noS", "curve-noL", "curve-none"):
            self.assertEqual(SUITE.edits(name)[0].path, "physics/strings.cpp")

    def test_names(self):
        edit = (variant.Edit("example", "a", "b"),)
        for items in (
            (),
            (("x", ()),),
            (("control", ()), ("CONTROL", edit)),
            (("control", ()), ("x", ())),
            (("control", ()), ("../bad", edit)),
            (("control", (1,)),),
        ):
            with self.assertRaises(ValueError):
                replace(SUITE, treatments=items)
        with self.assertRaises(ValueError):
            replace(SUITE, source="main")

    def test_patches(self):
        # Apply exact anchors only to the recorded engine. Later checkouts may change this source.
        ref = {
            path: variant.git("show", SUITE.source + ":engine/" + path).decode()
            for path in ("physics/strings.cpp", "parameters/felt.h")
        }
        for i, name in enumerate(ORDER):
            sources = ref.copy()
            for item in SUITE.edits(name):
                sources[item.path] = item.apply(sources[item.path])
            self.assertEqual("float surface =" in sources["parameters/felt.h"], not i & 1)
            self.assertEqual("float lowFelt =" in sources["parameters/felt.h"], not i & 2)
            self.assertEqual("const float beta = (felt.power" in sources["physics/strings.cpp"], bool(i & 4))

    def test_unchanged(self):
        for k in (21, 26, 27, 54, 55, 83, 84, 108):
            for v in (12, 31, 32, 111):
                r, old = example(k, v)
                invariant(r, old)
                r["control"]["pcm"] = "different"
                with self.assertRaises(ValueError):
                    invariant(r, old)
        for k, v, name in ((26, 12, "noS"), (84, 12, "curve-noS"), (55, 12, "noL"), (44, 32, "curve-noL")):
            r, old = example(k, v)
            r[name]["pcm"] = "changed"
            with self.assertRaises(ValueError):
                invariant(r, old)


class ContrastTest(unittest.TestCase):
    def test_band(self):
        np.testing.assert_allclose(
            f.remaining(-15, 10 * np.log10([0.01, 0.90, 0.94])),
            -15 + 10 * np.log10([0.99, 0.10, 0.06]),
            rtol=0,
            atol=1e-11,
        )
        self.assertTrue(np.isfinite(f.remaining(-50, -1e-17)))
        for value in (np.inf, np.nan, 0, 1):
            with self.assertRaises(ValueError):
                f.remaining(-15, value)
        self.assertAlmostEqual(
            study.clearance({"real": {"h2": -14, "concentration": 10 * np.log10(0.9), "margin": 20}}), 10
        )

    def test_interactions(self):
        # Third-order differences are not level averages. Values are paired before any summary.
        z = []
        for i in range(8):
            s, l, v = (int(bool(i & b)) for b in (1, 2, 4))
            z.append(5 + 2 * s + 4 * l + 6 * v + 2 * s * l - 4 * s * v + 8 * l * v + 12 * s * l * v)
        effects = f.effects([z, [42] * 8])
        for label, delta in {"S": 4, "L": 12, "V": 11, "SL": 8, "SV": 2, "LV": 14, "SLV": 12}.items():
            np.testing.assert_array_equal(effects[label][0], [delta, 0])
        self.assertEqual(set(effects["S"][1]), {0, 2, 4, 6})
        np.testing.assert_array_equal(effects["S"][1][6], [12, 0])
        for data in ([[1] * 7], [], [[np.nan] * 8]):
            with self.assertRaises(ValueError):
                f.effects(data)

    def test_exclusion(self):
        # Median improves by two but becomes worse after removing one key.
        x = f.errors([0, 4, 13], [0, 0, 0], [5, 6, 8])
        self.assertEqual(x["median_change"], -2)
        self.assertGreater(x["worst_leave_one_out"], 0)
        self.assertFalse(x["pass"])
        self.assertTrue(f.errors([1, 2], [0, 0], [2, 3])["pass"])
        self.assertFalse(f.errors([1], [0], [4])["pass"])

    def test_thresholds(self):
        series = {}
        for band, threshold in (("all", [0.1, 0.1, 0.1, 0.5, 0.5]), ("bass", [0.5] * 5)):
            series[band] = {"x": {"error": {"delta": threshold}}}
        group = {"own": {"maps": series}}
        self.assertEqual(panel.alerts(group, "x"), [])
        series["all"]["x"]["error"]["delta"][2] = float(np.nextafter(0.1, 1))
        self.assertEqual(panel.alerts(group, "x")[0][3], "attack")
