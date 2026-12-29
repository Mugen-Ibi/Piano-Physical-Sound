import unittest
from fractions import Fraction

import numpy as np

from research.experiments.coupled.handover import isolate, report, rounding
from research.experiments.coupled.precision import observer, repeat


class Switch(unittest.TestCase):
    def test_patch(self):
        for src in (observer.source(), repeat.source()):
            probe = isolate.instrument(src)
            self.assertEqual(probe.count("observe.dump(k,i,e0)"), 1)
            self.assertEqual(probe.count("++serial;"), 1)
            with self.assertRaises(ValueError):
                isolate.instrument(probe)

    def test_ties(self):
        x = np.array([0.0, -0.0, 1.0, -2.0, 10.0])
        cand, counts = rounding.choices(x, -x)
        self.assertEqual(max(counts.values()), 0)
        for q, w in cand.values():
            self.assertEqual(q.tobytes(), x.tobytes())
            self.assertEqual(w.tobytes(), (-x).tobytes())

    def test_fraction(self):
        u = 2.0**-23
        for x, v in [
            (1 + 0.5 * u, -1 - 0.5 * u),
            (-1 - 0.99 * u, 1 + 0.25 * u),
            (1 + 0.999 * u, -0.125 * u),
            (2.0**-150, -1e-45),
            (0.0, -0.0016),
        ]:
            cand, _ = rounding.choices(np.array([x]), np.array([v]))

            def adjacent(z):
                a = np.float32(z)
                b = np.nextafter(a, np.float32(np.inf if z > float(a) else 0.0))
                return sorted({float(a), float(a if float(a) == z else b)})

            exact = []
            for a in adjacent(abs(x)):
                for b in adjacent(abs(v)):
                    r = Fraction(a) ** 2 + Fraction(b) ** 2
                    if r <= Fraction(x) ** 2 + Fraction(v) ** 2:
                        d = (Fraction(a) - Fraction(abs(x))) ** 2 + (Fraction(b) - Fraction(abs(v))) ** 2
                        exact.append((a, b, d, r))
            for name, winner in (("P", min(exact, key=lambda r: r[2])), ("R", max(exact, key=lambda r: r[3]))):
                q, w = cand[name]
                self.assertEqual((abs(q[0]), abs(w[0])), winner[:2])

    def test_replay(self):
        r = {"handoff": 4, "active": 4, "frames": 5, "initial": 0.25, "switch_x": 0.0, "switch_energy": 0.0}
        a = np.array([0.0, 4.0, 0.25, 2.0, 0.0, 0.0, 1.0, -1.0, 0.25, -0.25, 1.0, 1.0])
        (row,) = report.split(a, [r])
        z = report.summarize([report.measure(*row)], 1)
        self.assertEqual(z["methods"]["T"]["metrics"]["state"]["max"], 0.0)
        for bad in (a[1:], np.append(a, 0.0), a[:-1]):
            with self.assertRaises(ValueError):
                list(report.split(bad, [r]))
        with self.assertRaises(ValueError):
            report.measure(0, dict(r, switch_energy=1e-6), row[-1])


if __name__ == "__main__":
    unittest.main()
