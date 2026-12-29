"""Synthetic stereo tests for the partial-sum diagnostic (no external data)."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import strain


class StrainTest(unittest.TestCase):
    def test_mixed_tones(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "test.wav"
            for rate in (44100, 48000, 96000):
                t = np.arange(rate) / rate
                b = .00033

                def mode(n):
                    return 440 * 2**(-9/12) * n * np.sqrt((1 + b*n*n) / (1 + b))

                line = np.cos(2*np.pi*mode(13)*t)
                combo = np.cos(2*np.pi*(mode(6) + mode(7))*t)
                for amplitude in (0., .1):
                    x = line + amplitude*combo
                    wavfile.write(path, rate, np.column_stack((x, -x)))
                    result = strain.analyze(path, 60, dict(pitch=0, B_micro=b*1e6))
                    for period in ("early", "late"):
                        self.assertAlmostEqual(result[period][13], amplitude**2/(1+amplitude**2), delta=1e-5)
                        self.assertNotIn(6, result[period])
                with self.assertRaises(ValueError):
                    strain.analyze(path, 60, dict(pitch=0, B_micro=None))
                wavfile.write(path, rate, np.zeros((rate, 2)))
                with self.assertRaises(ValueError):
                    strain.analyze(path, 60, dict(pitch=0, B_micro=b*1e6))

    def test_pair_validation(self):
        for split in ("dev", "holdout", "other"):
            with self.assertRaises(ValueError):
                strain.measure(dict(layers=["f=102"], split=split, recordings=[]), Path(), Path())


if __name__ == "__main__":
    unittest.main()
