"""Off-partial power and alignment checks without external recordings."""
import contextlib
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import halo


class HaloTest(unittest.TestCase):
    def test_power_fraction_and_stretch(self):
        rate, pitch, b = 44100, 200, .001
        t = np.arange(rate) / rate
        stretched = pitch * 12 * np.sqrt((1 + b * 12**2) / (1 + b))
        # Main partial is shifted well away from 2400 Hz. A half-amplitude
        # component lies outside every partial, and 5 kHz is out of band.
        x = np.sin(2*np.pi*stretched*t) + .5*np.sin(2*np.pi*1500*t) + np.sin(2*np.pi*5000*t)
        actual, = halo.residual(x, rate, pitch, b, (110,))
        self.assertAlmostEqual(actual, 10*np.log10(.25/1.25), places=3)
        wrong, = halo.residual(x, rate, pitch, 0, (110,))
        self.assertGreater(wrong, -.01)

    def test_independent_windows(self):
        rate = 48000
        t = np.arange(3 * rate) / rate
        x = np.sin(2*np.pi*200*t)
        for ms, amplitude in zip(halo.START_MS, [.2, .5, .1]):
            select = (t >= ms/1000) & (t < ms/1000 + .5)
            x[select] += amplitude * np.sin(2*np.pi*300*t[select])
        expected = [10*np.log10(a*a/(1+a*a)) for a in [.2, .5, .1]]
        np.testing.assert_allclose(halo.residual(x, rate, 200, .00015, halo.START_MS),
                                   expected, atol=.002)

    def test_real_fit_and_pedal_change(self):
        rate, b = 48000, .0007
        t = np.arange(3 * rate) / rate
        base = sum(np.sin(2*np.pi*t*440*n*np.sqrt((1+b*n*n)/(1+b))) / n for n in range(1, 7))

        def take(amplitude):
            x = base + amplitude * np.sin(2*np.pi*t*650)
            x[t < .1] = 0
            return rate, np.column_stack([x, .8*x])

        dry, full = take(.1), take(.3)
        model = halo.levels("A4", dry, full, reference=False)
        # Triple the off-partial amplitude. Its power goes up ninefold,
        # and the denominator gains eight times the original residual.
        fraction = 10**(model["dry_110_610_ms"] / 10)
        expected = 10*np.log10(9 / (1 + 8 * fraction))
        self.assertAlmostEqual(model["full_minus_dry_110_610_ms"], expected, delta=.01)
        mono = [(rate, x[:, 0]) for _, x in (dry, full)]
        ref = halo.levels("A4", *mono, reference=True)
        for metric in ref:
            self.assertAlmostEqual(ref[metric], model[metric], delta=.01)

    def test_bad_input(self):
        x = np.ones((144000, 2))
        for pcm in [x[:, 0], x[:800], x*np.nan, x*0, x * [-1, 1]]:
            with self.assertRaises(ValueError):
                halo.analyze((48000, pcm), "C1", True, reference=False)
        with self.assertRaises(ValueError):
            halo.residual(x[:500, 0], 48000, 440, .0007, (110,))

    def test_exclusive_output(self):
        with TemporaryDirectory() as folder:
            dest = Path(folder) / "new.json"
            args = ["halo", "--ref", "ref", "--damp", "damp", "--out", str(dest)]
            with patch.object(sys, "argv", args), patch.object(halo, "measure", return_value={"summary": {}}) as run:
                halo.main()
                self.assertEqual(json.loads(dest.read_text(encoding="utf-8")), {"summary": {}})
                dest.write_bytes(b"keep")
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    halo.main()
                self.assertEqual(dest.read_bytes(), b"keep")
                run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
