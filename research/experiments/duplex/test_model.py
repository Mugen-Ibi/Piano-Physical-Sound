import unittest

import numpy as np

from . import model as m


def unison(coupled=True):
    n = 6 if coupled else 3
    return m.System(np.full(n, 1500.0), np.full(n, 0.65), np.full(n, np.sqrt(2.5 / 3)), 1500.0)


class Duplex(unittest.TestCase):
    def test_spacing(self):
        for b in (0.0, 1e-14, 0.0009, 0.1):
            r = np.array([1.8, 2, 4])
            q = m.length_ratio(b, r)
            np.testing.assert_allclose(q * q * (1 + b * q * q) / (1 + b), r * r, rtol=1e-14, atol=1e-15)
        with self.assertRaises(ValueError):
            m.length_ratio(-0.1, np.ones(3))

    def test_no_tail(self):
        for fs in (None, *m.RATES):
            for ms, (main, tail, out, wire, _) in m.integrate(unison(False), fs).items():
                self.assertAlmostEqual(main, np.exp(-2 * (0.65 + 2.5) * ms / 1000), places=10)
                self.assertEqual(tail, 0.0)
                if fs is None:
                    self.assertAlmostEqual(out, (1 - main) * 2.5 / 3.15, places=10)
                self.assertAlmostEqual(main + out + wire, 1, places=10)

    def test_tuned(self):
        for fs in (None, *m.RATES):
            for ms, (main, tail, out, _, _) in m.integrate(unison(), fs).items():
                t = ms / 1000
                fade = np.exp(-1.3 * t)
                r = np.exp(-5 * t)
                self.assertAlmostEqual(main, fade * (1 + r) ** 2 / 4, places=10)
                self.assertAlmostEqual(tail, fade * (1 - r) ** 2 / 4, places=10)
                if fs is None:
                    self.assertAlmostEqual(out, 2.5 / 5.65 * (-np.expm1(-2 * 5.65 * t)), places=10)

    def test_silent_port(self):
        d = unison()
        d.port[:] = 0
        for fs in (None, 48000):
            for ms, (main, tail, out, _, _) in m.integrate(d, fs).items():
                self.assertAlmostEqual(main, np.exp(-1.3 * ms / 1000), places=10)
                self.assertEqual(out, 0.0)
                self.assertEqual(tail, 0.0)

    def test_direct_iteration(self):
        d = unison()
        d.hz[:] += [-1.0, -0.01, 0.51, 50.0, 52.0, 90.0]
        d.rates[3:] *= 0.5
        n = 44100
        x = d.initial()
        rot = np.exp(d.diagonal() / n)
        norm = np.linalg.norm(d.port)
        axis = d.port / norm
        loss = -np.expm1(-(norm**2) / n)
        sent = 0.0
        spent = 0
        for ms, (main, tail, out, _, _) in m.integrate(d, n).items():
            end = ms * n // 1000
            for _ in range(end - spent):
                x *= rot
                along = axis @ x
                sent += loss * (2 - loss) * abs(along) ** 2
                x -= loss * along * axis
            spent = end
            self.assertAlmostEqual(np.linalg.norm(x[:3]) ** 2, main, places=10)
            self.assertAlmostEqual(np.linalg.norm(x[3:]) ** 2, tail, places=10)
            self.assertAlmostEqual(sent, out, places=10)

    def test_detuned_solution(self):
        # Identical members of each triad collapse to a 2x2 system. Half
        # the frequency difference enters the trace-free matrix.
        for cents in (0.0, 1.0, 5.0, 25.0, 50.0, -100.0, 190.0):
            d = unison()
            d.hz[3:] *= np.exp2(cents / 1200)
            half = np.pi * (d.hz[3] - d.hz[0])
            root = np.lib.scimath.sqrt(2.5**2 - half**2)

            def exact(t, root=root, half=half):
                s = np.sinh(root * t) / root
                fade = np.exp(-3.15 * t)
                return fade * (np.cosh(root * t) + 1j * half * s), -fade * 2.5 * s

            for ms, (main, tail, out, _, _) in m.integrate(d).items():
                t = ms * 0.001
                x, y = exact(t)
                self.assertAlmostEqual(main, abs(x) ** 2, places=11)
                self.assertAlmostEqual(tail, abs(y) ** 2, places=11)
                if ms:
                    # Midpoints are only an independent integration check.
                    x, y = exact((np.arange(100 * ms) + 0.5) * 0.00001)
                    self.assertLess(abs(out - 5 * np.mean(abs(x + y) ** 2) * t), 3e-9)

    def test_invalid_input(self):
        for field, value in (("hz", 18000), ("rates", -0.5), ("port", float("inf"))):
            obj = unison()
            getattr(obj, field)[0] = value
            with self.assertRaises(ValueError):
                m.integrate(obj)
        with self.assertRaises(ValueError):
            m.integrate(unison(), 44001)


if __name__ == "__main__":
    unittest.main()
