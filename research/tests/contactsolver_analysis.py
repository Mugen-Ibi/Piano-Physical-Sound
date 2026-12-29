"""Numerical and instrumentation checks for R16. No recordings or compiler required."""
import math
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/tools"))
import contactsolver as solver


def parameters(**updates):
    return dict(x0=0.00033489614725112915, xf=0.000707095954567194,
                c=1.7548464938954567e-6, dt=2.2675736545352265e-5,
                K=3007.3583984375, p=2.591379165649414, eta=.11999999731779099) | updates


class ContactSolver(unittest.TestCase):
    def test_record_the_converged_force(self):
        # The fourth strike on MIDI 51 at 44.1 kHz. Replay the same scalar equation.
        root = solver.midpoint_root(parameters())
        self.assertAlmostEqual(root, 203.14755433, places=6)
        self.assertGreater(abs(251.976547241 - root), 48.)
        self.assertLess(abs(203.14755249 - root), 2.e-6)

    def test_linear_case(self):
        row = parameters(K=10., p=1., eta=0.)
        exact = 500 * row["K"] * (row["x0"] + row["xf"]) / (1 + 500 * row["K"] * row["c"])
        self.assertAlmostEqual(solver.midpoint_root(row), exact, places=12)

    def test_unilateral_contact_and_saturation(self):
        self.assertEqual(solver.midpoint_root(parameters(x0=-.001)), 0.)
        self.assertEqual(solver.midpoint_root(parameters(xf=.01)), 950.)
        self.assertGreater(solver.midpoint_root(parameters(x0=0., xf=1.e-7)), 0.)

    def test_surface_drag_changes_sign(self):
        closing = parameters(x0=0., xf=1.e-4)
        separating = parameters(x0=1.e-4, xf=0.)
        for row, direction in ((closing, 1), (separating, -1)):
            change = solver.midpoint_root(row | dict(surface=.5)) - solver.midpoint_root(row)
            self.assertGreater(direction * change, 0.)

    def test_reject_invalid_state(self):
        for bad in (parameters(dt=0.), parameters(eta=-.1), parameters(xf=math.nan), parameters(c=-1.)):
            with self.assertRaises(ValueError):
                solver.midpoint_root(bad)

    def test_instrumentation(self):
        source = (ROOT / "engine/physics/strings.cpp").read_text(encoding="utf-8")
        observed = solver.instrument(source)
        self.assertEqual(observed.count("solveContact(input, stats)"), 1)
        self.assertEqual(observed.count("record(*this, push);"), 1)
        self.assertIn("stalls = stats.stalls;\n        return force;", observed)
        self.assertIn("recordedPrediction=freeCompression;", observed)
        scalar = """#include "numerics/contact.h"
struct Key {
        float freeCompression = xh + dt * vh - sum(projection) - (bc * bx + bs * bv) * bShape;
        const float force = solveContact(input);
        compression = xh - sum(y) - bShape * bx;
};"""
        previous = solver.instrument(scalar)
        self.assertIn("const float force = solveContact(input, stats);", previous)
        self.assertNotIn("return force;", previous)
        for bad in ("", source * 2, source.replace("solveContact(input)", "unknown(input)")):
            with self.assertRaises(ValueError):
                solver.instrument(bad)
        with self.assertRaises(ValueError):
            solver.instrument(source, gradient=True)

    def test_historical_unbraced_branch(self):
        line = "force = candidate > lo && candidate < hi ? candidate : .5f * (lo + hi);"
        # An extra statement inserted immediately below an unbraced else
        # would silently change the clamp branch.
        branch = "else\n                    " + line
        source = """struct Key {
        float freeCompression = xh + dt * vh - sum(projection) - (bc * bx + bs * bv) * bShape;
        for (int it = 0; it < 7; ++it) {
            float candidate = force + residual / slope;
            if (candidate > 950.f)
                force = 950.f;
            """ + branch + """
        }
        compression = xh - sum(y) - bShape * bx;
        };"""
        observed = solver.instrument(source)
        self.assertIn(branch, observed)
        self.assertEqual(observed.count("++iters;"), 1)
        self.assertEqual(observed.count("stalls += candidate == force;"), 1)
        self.assertEqual(observed.count("record(*this, push);"), 1)
        for bad in ("", source * 2):
            with self.assertRaises(ValueError):
                solver.instrument(bad)


if __name__ == "__main__":
    unittest.main()
