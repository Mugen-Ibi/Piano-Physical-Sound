"""Model-order and timing controls for the R86 diagnostics, without recordings."""
import unittest

import numpy as np

from research.experiments.tail86 import measure, poles, third


class TailAnalysis(unittest.TestCase):
    def test_interval(self):
        t = measure.CENTERS
        level = np.zeros((len(t), 4, 2))
        level[:, 1, 0] = np.interp(t, [400, 600, 860, 1200], [0, -24, -16, -30])
        level[:, 2, 1] = -.01 * t
        margin = np.full_like(level, 21.)
        valid, out = measure.detail(level, margin, True)
        self.assertTrue(valid.all())
        np.testing.assert_allclose(out[1, 0, [0, 2, 3]], [8, 600, 860])
        np.testing.assert_allclose(out[2, 1, :2], [0, 0], atol=1.e-9)
        margin[t == 600, 1, 0] = 9.99
        self.assertFalse(measure.detail(level, margin, True)[0][1, 0])

    def test_out_of_time(self):
        t = poles.TIMES[:, None] * .001
        a = np.exp((-2j * np.pi * 1.25 - 2) * t) * np.array([1, .6j])
        b = np.exp((2j * np.pi * 1.96 - 3.1) * t) * np.array([.6 + .3j, .52])
        c = np.exp((2j * np.pi * 4.2 - 1.61) * t) * np.array([.22 + .12j, .24])
        noise = np.random.default_rng(128).normal(0, .001, a.shape)
        for model, simpler, full in [(poles, a, a+b), (third, a+b, a+b+c)]:
            with self.subTest(fit=model.__name__):
                self.assertFalse(model.classify(simpler)['predicts'])
                self.assertTrue(model.classify(full)['predicts'])
                self.assertTrue(model.classify(full + noise)['predicts'])
                # A purely in-window fit cannot see a later phase reversal.
                changed = full.copy()
                changed[poles.TIMES >= 1010] *= -1
                self.assertFalse(model.classify(changed)['predicts'])
