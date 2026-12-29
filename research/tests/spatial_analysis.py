"""Synthetic checks of spatial.py, independent of the comparison recordings."""
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "research/tools"))
import spatial


class SpatialTest(unittest.TestCase):
    def test_phase_and_balance(self):
        phase = 2 * np.pi * 375 * np.arange(9600) / 48000
        left = np.cos(phase)

        def cues(right):
            values, _ = spatial.spectrum(np.column_stack((left, right)), 48000)
            return spatial.summarize([(values, values)])["bands"]["250-500"]

        self.assertEqual(cues(left)["side_db"]["reference_mean"], -120)
        self.assertEqual(cues(-left)["mono_db"]["reference_mean"], -120)
        self.assertEqual(cues(-left)["correlation"]["reference_mean"], -1)
        quarter = cues(.5 * np.sin(phase))
        self.assertAlmostEqual(quarter["balance_db"]["reference_mean"], -6.0206, places=4)
        self.assertAlmostEqual(quarter["side_db"]["reference_mean"], -3.0103, places=4)
        self.assertEqual(quarter["correlation"]["reference_mean"], 0)
        self.assertEqual(quarter["quadrature"]["reference_mean"], 1)

    def test_band_gate_uses_reference_only(self):
        phase = 2 * np.pi * np.arange(9600) / 48000
        low, high = np.sin(90 * phase), np.sin(3000 * phase)

        def stereo(x):
            return spatial.spectrum(np.column_stack((x, .5 * x)), 48000)[0]

        report = spatial.summarize([(stereo(low + .01 * high), stereo(.01 * low + high))])
        self.assertEqual(report["summary"]["count"], 1)
        self.assertEqual(report["bands"]["2000-4000"]["count"], 0)
        self.assertAlmostEqual(report["bands"]["25-125"]["power_db"]["mae"], 40, places=3)

    def test_frame_gate_is_shared(self):
        fs = spatial.ensemble.RATE
        x = np.zeros((fs, 2))
        x[fs // 2:] = np.random.default_rng(2).normal(size=(fs // 2, 2))
        ref, gate = spatial.spectrum(x, fs, music=True)
        self.assertFalse(gate[0])
        self.assertTrue(gate[-1])
        x[:fs // 4] = 20
        model, _ = spatial.spectrum(x, fs, music=True, active=gate)
        np.testing.assert_array_equal(ref, model)

    def test_tone_files(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "note.wav"
            x = np.random.default_rng(5).normal(size=(48000, 2))
            wavfile.write(path, 48000, x)
            self.assertEqual(len(spatial.tones(path)), 2)
            for bad in (x[:, 0], x[:1200], x * 0, x + np.nan):
                wavfile.write(path, 48000, bad)
                with self.assertRaises(ValueError):
                    spatial.tones(path)

    def test_split_selection(self):
        # No external files are opened, including for the reserved split.
        x = np.random.default_rng(7).normal(size=(9600, 2))
        note = spatial.spectrum(x, 48000)[0]
        for split, count in (("dev", 59), ("holdout", 29)):
            with patch.object(spatial.ensemble, "read_audio", return_value=x) as clips, \
                    patch.object(spatial, "tones", return_value=[note, note]) as notes:
                report = spatial.measure(split, Path("ref"), Path("tones"), Path("music"))
            self.assertEqual(report["pcd"]["summary"]["count"], 35)
            self.assertEqual(report["plath_20_200_ms"]["broadband"]["count"], count)
            files = [c.args[0].stem for c in clips.call_args_list[::2]]
            self.assertEqual(files, list(map(str, spatial.ensemble.SPLITS[split])))
            keys = [int(c.args[0].stem.split("-")[0]) for c in notes.call_args_list[::2]]
            self.assertTrue(all((k % 3 == 1) == (split == "holdout") for k in keys))


if __name__ == "__main__":
    unittest.main()
