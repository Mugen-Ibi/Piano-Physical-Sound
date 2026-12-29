"""Keep developmental release tests within their authorized cohort."""

from pathlib import Path
import unittest
from unittest import mock

import numpy as np

from research.experiments.release import common as c


def example(key, kind="NO", ext="wav"):
    return Path(f"MAPS_ISOL_{kind}_P_S0_M{key}_ENSTDkCl.{ext}")


class ReleaseInputs(unittest.TestCase):
    def test_restricted_cohort(self):
        for kind in ("NO", "ST", "RE"):
            for key in (21, 60, 108):
                self.assertEqual(c.identify(example(key, kind))[1], kind)
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("opened reference")):
            for k in (18, 59, 61, 111):
                with self.assertRaisesRegex(ValueError, "development"):
                    c.event(example(k))
            for path in (example(60, "CH"), example(60, ext="mid")):
                with self.assertRaises(ValueError):
                    c.event(path)

    def test_validate_entire_manifest_before_opening(self):
        with mock.patch.object(Path, "glob", return_value=[example(60)]):
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                c.cohort()
        with mock.patch.object(Path, "glob", return_value=[example(60), example(62)]):
            with self.assertRaisesRegex(ValueError, "development"):
                c.cohort()

    def test_pedal_and_repetition_must_match(self):
        notes = [(1.0, 2.0, 60, 80)]
        with mock.patch.object(Path, "read_bytes", return_value=b"synthetic"):
            with mock.patch.object(c.m, "parse", return_value=(notes, [])):
                with self.assertRaisesRegex(ValueError, "number"):
                    c.event(example(60, "RE"))
                m, key, _, performance = c.event(example(60))
                self.assertEqual((m[1], key, performance.notes), ("NO", 60, notes))
                with self.assertRaisesRegex(ValueError, "pedal"):
                    c.event(Path(example(60).name.replace("_S0_", "_S1_")))

    def test_alignment_and_background_end(self):
        rate = 48000
        z = np.zeros((rate, 2))
        self.assertEqual(c.first_offset(z, rate, 0.5, background_end=0.21), 0.0)
        z[round(0.512 * rate) :] = 0.1
        self.assertAlmostEqual(c.first_offset(z, rate, 0.5, background_end=0.21), 0.012)
        z[round(0.23 * rate) : round(0.30 * rate)] = 1.0
        self.assertAlmostEqual(c.first_offset(z, rate, 0.5, background_end=0.21), 0.012)
        self.assertEqual(c.first_offset(z, rate, 0.5, background_end=0.32), 0.0)
        with self.assertRaises(ValueError):
            c.highpass(rate, z[:, 0])
        z[33, 0] = np.nan
        with self.assertRaises(ValueError):
            c.highpass(rate, z)


if __name__ == "__main__":
    unittest.main()
