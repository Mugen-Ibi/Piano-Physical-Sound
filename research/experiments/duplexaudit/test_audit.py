import unittest

import numpy as np

from .audit import MS, PEAK_TOL, RATES, modes, peak, spectrum


class SpectralCheck(unittest.TestCase):
    def test_two_identical_triads(self):
        # At B=0 and q=2, the bright direction has main/rear weights 1:2.
        # The dark direction loses energy only through the individual wires.
        alpha = 0.65
        for beta in (0.2, 2.5):
            note = dict(f=440, fn=880, b=0, wire1=0, wire2=0, wire3=0, wire=alpha, bridge=beta)
            freq, loss, port = modes(note, "tuned")
            np.testing.assert_allclose(port[3:] ** 2, 2 * beta / 3)

            def tail(t, beta=beta):
                return 2 / 9 * np.exp(-2 * alpha * t) * (1 - np.exp(-3 * beta * t)) ** 2

            for fs in RATES:
                state, heat, pair, weight, _ = spectrum(freq, loss, port, fs)
                if not fs:
                    t = min(0.6, np.log1p(3 * beta / alpha) / (3 * beta))
                    high, when = peak(pair, weight)
                    self.assertAlmostEqual(high, tail(t), delta=PEAK_TOL)
                    self.assertAlmostEqual(high, tail(when), delta=1e-14)
                total = alpha + 3 * beta
                fraction = beta / total
                if fs:
                    # One step dissipates wire heat before common port heat.
                    fraction = (
                        np.exp(-2 * alpha / fs) * np.expm1(-6 * beta / fs) / (3 * np.expm1(-2 * total / fs))
                    )
                for ms in MS:
                    t = ms / 1000
                    bright, dark = np.exp(-2 * total * t) / 3, 2 * np.exp(-2 * alpha * t) / 3
                    board = fraction * (1 - np.exp(-2 * total * t))
                    expected = [bright + dark - tail(t), tail(t), board, 1 - bright - dark - board]
                    np.testing.assert_allclose(state(t), expected, atol=1e-10, rtol=0)
                exact = fraction * (np.exp(-2 * total * 0.42) - np.exp(-2 * total * 0.6))
                self.assertAlmostEqual(heat(0.42, 0.6)[0], exact, delta=1e-10)
