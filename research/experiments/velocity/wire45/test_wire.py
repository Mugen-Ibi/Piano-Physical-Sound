"""Small independent cases for the R45e force reconstruction."""

import unittest

import numpy as np

from . import replay as r


def fixture(wires):
    # Exactly representable coefficients. A quarter turn also catches sign errors.
    tab = np.zeros((3, 15), dtype="<f4")
    tab[:, 0] = (300, 1000, 3000)
    tab[:, 1] = (0.25, 0.5, 1)
    tab[:, 2] = 0.125
    tab[:, 3:7] = [1, 0.5, 0.5, 0.25]
    tab[:, 8 : 7 + 2 * wires : 2] = 0.5
    tab[:, 13] = 0.75
    force = np.array([1, -0.5], dtype="<f4")
    stops = [2, 4, 7]
    state = np.zeros((3, 3, 4, 2), dtype="<f4")
    for n, g in enumerate(tab[:, 1]):
        normal = tangent = 0j
        for i, f in enumerate([1, -0.5, 0, 0, 0, 0, 0], 1):
            drive = 1j * f * float(g)
            normal = -0.5j * (normal + drive) * (1 - 0.125 * wires)
            tangent = 0.75 * (tangent + drive)
            if i in stops:
                state[stops.index(i), n, :wires, :] = normal.real, normal.imag
                state[stops.index(i), n, 3, :] = tangent.real, tangent.imag
    return ((21, 12), wires, tab, force, state), stops


class TestWire(unittest.TestCase):
    def test_known_closed_form(self):
        for count in (1, 2, 3):
            data, stops = fixture(count)
            shapes, errors = r.propagate([data], stops)
            self.assertLess(max(errors[0].values()), 1e-12)
            expected = np.array([-0.5 - 1j] * count + [0j] * (3 - count) + [0.5j])
            np.testing.assert_allclose(shapes[0][:, 2], expected)
            self.assertAlmostEqual(r.ratio(data[2], shapes[0]), 10 * np.log10(4.0))

    def test_loss_mutation(self):
        d, steps = fixture(3)
        d[2][:, 2] = 0.0625
        with self.assertRaises(ValueError):
            r.propagate([d], steps)

    def test_unstable(self):
        d, steps = fixture(1)
        d[2][:, 13] = 1.0
        with self.assertRaisesRegex(ValueError, "rotation"):
            r.propagate([d], steps)

    def test_no_fundamental_and_boundaries(self):
        d, _ = fixture(1)
        q = d[2]
        q[:, 0] = (301, 250, 2000)
        w = np.ones((4, 3), dtype=complex)
        w[:, 0] = 100
        self.assertAlmostEqual(r.ratio(q, w), 0)
        for bad in (1500, 4000):
            q[:, 0] = (301, 250, bad)
            with self.assertRaises(ValueError):
                r.ratio(q, w)

    def test_coherent(self):
        d, _ = fixture(2)
        z = np.zeros((4, 3), dtype=complex)
        z[0, :] = 1j
        z[1, 2] = -1j
        self.assertAlmostEqual(r.ratio(d[2], z), 10 * np.log10(2.0))
        with self.assertRaises(ValueError):
            r.ratio(d[2], z, True, True)

    def test_priority(self):
        def table(count, strong, other):
            def row(k):
                values = {x: 0 for x in r.STAGES}
                values["shape"] = strong if k < count else 0
                values["loaded"] = other if k < count else 0
                return {str(t): {"width": values, "part": values} for t in (200, 400, 600)}

            data = {str(k): row(k - 21) for k in range(21, 69)}
            return r.summarize(data)["21-44"]["200"]["majority"]

        self.assertEqual(table(13, 2.01, -2), ["shape"])
        self.assertEqual(table(12, 3, 0), [])
        self.assertEqual(table(13, 2, 1), [])
        self.assertEqual(table(24, 3, -3), [])


if __name__ == "__main__":
    unittest.main()
