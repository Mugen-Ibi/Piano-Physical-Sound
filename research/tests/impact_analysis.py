"""Optional offline checks for research/tools/impact.py using synthetic stereo signals."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import impact


class ImpactTest(unittest.TestCase):
    def test_band_and_decay(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "signal.wav"
            for rate in (32000, 44100, 48000, 96000, 192000):
                with self.subTest(rate=rate):
                    seconds = np.arange(round(2.2 * rate)) / rate
                    f = 440 * 2**((96 - 69) / 12)
                    y = np.sin(2 * np.pi * f * seconds) * np.exp(-seconds)
                    # Exact cancellation in mono must not erase the decaying F1.
                    stereo = np.column_stack((y, -y))
                    wavfile.write(path, rate, stereo)
                    tone = impact.analyze(path, 96)
                    expected = -20 * (1.8 - .05) / np.log(10)
                    self.assertAlmostEqual(tone["fundamental_tail"], expected, delta=.1)
                    self.assertLess(tone["knock_attack"], -75)
                    self.assertLess(tone["off_partial_attack"], -47)
                    knock = .4 * np.exp(-75 * seconds) * np.sin(2 * np.pi * 960 * seconds)
                    wavfile.write(path, rate, stereo + knock[:, None])
                    together = impact.analyze(path, 96)
                    self.assertAlmostEqual(together["knock_attack"], -15.5, delta=.2)
                    self.assertLess(together["knock_sustain"], -50)

    def test_invalid_audio(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "invalid.wav"
            x = np.zeros((96000, 2))
            for bad in (x, x[:, 0], x[:1200], x + np.nan):
                wavfile.write(path, 48000, bad)
                with self.assertRaises(ValueError):
                    impact.analyze(path, 96)

    def test_incomplete_or_mixed_report(self):
        with TemporaryDirectory() as temp:
            for split in ("dev", "holdout", "all"):
                report = dict(split=split, layers=["f=102"], recordings=[])
                with self.assertRaises(ValueError):
                    impact.measure(report, Path(temp), Path(temp))


if __name__ == "__main__":
    unittest.main()
