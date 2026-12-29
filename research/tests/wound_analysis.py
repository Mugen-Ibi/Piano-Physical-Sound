"""Independent checks of the optional bass diagnostics, without recordings."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import wound


class WoundTest(unittest.TestCase):
    def test_sum_and_neighbours(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "bass.wav"
            rate = 48000
            t = np.arange(2 * rate) / rate
            b = .00006

            def mode(n):
                return 55 * n * np.sqrt((1 + b * n**2) / (1 + b))

            def measure(mix):
                y = np.cos(2 * np.pi * mode(28) * t)
                y += mix * np.cos(2 * np.pi * (mode(13) + mode(15)) * t)
                wavfile.write(path, rate, np.column_stack((y, -y)))
                return wound.analyze(path, 33, dict(pitch=0, B_micro=b * 1e6))

            # The strong 28th partial should not register as f13 + f15.
            for name in ("early", "late"):
                self.assertAlmostEqual(measure(0)["sum_band_" + name], -50, delta=.01)
                self.assertAlmostEqual(measure(.2)["sum_band_" + name],
                                       10 * np.log10(.04 / 1.04), delta=.1)
            overlap = wound.analyze(path, 21, dict(pitch=0, B_micro=160))
            self.assertNotIn("sum_band_early", overlap)
            with self.assertRaises(ValueError):
                wound.analyze(path, 33, dict(pitch=0, B_micro=None))

    def test_report(self):
        for split in ("dev", "holdout", "all"):
            with self.assertRaises(ValueError):
                wound.measure(dict(layers=["f=102"], split=split, recordings=[]), Path(), Path())


if __name__ == "__main__":
    unittest.main()
