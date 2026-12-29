"""Synthetic checks for R06. No piano build or research recording required."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import pedal_study as study


class PedalTest(unittest.TestCase):
    def test_fixed_reference_and_moving_fraction(self):
        rate = 48000
        t = np.arange(3 * rate) / rate
        x = np.zeros_like(t)
        primary = np.array([1., .5, .25])
        residual = np.array([.25, .125, .125])
        for ms, a, b in zip(study.halo.START_MS, primary, residual, strict=True):
            mask = (t >= ms / 1000) & (t < (ms + 500) / 1000)
            x[mask] = a * np.sin(2 * np.pi * 200 * t[mask]) + b * np.sin(2 * np.pi * 300 * t[mask])
        fixed, fraction = study.off_partial(x, rate, 200, .0001)
        total = primary ** 2 + residual ** 2
        np.testing.assert_allclose(fixed, 10 * np.log10(residual ** 2 / total[0]), atol=.002)
        np.testing.assert_allclose(fraction, 10 * np.log10(residual ** 2 / total), atol=.002)
        with self.assertRaises(ValueError):
            study.off_partial(x[:rate], rate, 200, .0001)

    def test_alignment_and_scale(self):
        rate = 44100
        t = np.arange(rate * 3) / rate
        f, b = 440, .0007
        x = sum(np.sin(2 * np.pi * t * f * n * np.sqrt((1 + b*n*n)/(1+b))) / n for n in range(1, 7))
        x += .12 * np.sin(2 * np.pi * t * 630)
        x[t < .1] = 0
        ref = study.measure((rate, x), "A4", "part", True)
        stereo = np.column_stack((x, .5 * x))
        model = study.measure((rate, stereo), "A4", "part", False)
        scaled = study.measure((rate, 2 * stereo), "A4", "part", False)
        for k in ("off", "fraction", "release"):
            np.testing.assert_allclose(scaled[k], model[k], atol=1.e-8)
        # Unlike the synthetic trigger, the reference onset is thresholded.
        for k in ("off", "fraction"):
            np.testing.assert_allclose(ref[k], model[k], atol=.002)
        for bad in (x, stereo[:100], stereo*0, stereo*np.nan, np.column_stack((x, -x))):
            with self.assertRaises(ValueError):
                study.measure((rate, bad), "A4", "part", False)

    def test_exclusion_uses_only_recording(self):
        obs = [dict(off=np.array([-30., -40., -50.]), fraction=np.zeros(3))]
        model = [dict(off=np.array([-33., -40., -90.]), fraction=np.ones(3),
                      release=np.array([-5., -80.]))]
        metrics = study.summary(obs, model, np.array([-48.]), {0: [[-5., -40.]]})
        self.assertEqual(metrics["prominent_count"], 2)
        self.assertEqual(metrics["prominent_mae"], 1.5)
        self.assertEqual(metrics["release_mae"]["0"], 0.0)
        self.assertEqual(metrics["fraction_mae"], 1.0)


if __name__ == "__main__":
    unittest.main()
