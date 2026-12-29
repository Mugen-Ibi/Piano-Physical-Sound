"""Independent invariants for R41h, including differences that disappear numerically."""

import math
import unittest

import numpy as np

from . import differences as subject


class Inputs(unittest.TestCase):
    def setUp(self):
        self.x = np.zeros((4097, 2), dtype="<f4")
        self.x[:, 0] = np.linspace(-0.75, 0.85, len(self.x), dtype="<f4")
        self.x[:, 1] = -0.25
        self.fields = [56, 96000, 2, 0, 0, 0, 0, 0, 0, 0, 4097, 0]

    def call(self, data, state=None, event=b""):
        return (
            (2, 96000, 64, 1),
            0,
            b"header",
            event,
            subject.signals.STATE.pack(*(state or self.fields)),
            data.tobytes(),
        )

    def summary(self, y):
        row = subject.history(2, (2, 96000, 64, 1), [(self.call(self.x), self.call(y))])
        return subject.summarize([row])

    def test_identity_and_empty(self):
        for x in (self.x, np.zeros_like(self.x)):
            self.x = x
            stats = self.summary(x)
            self.assertEqual(stats["outputs"], 0)
            self.assertEqual(stats["words"], 0)
            for kind in subject.SIGNALS:
                self.assertIsNone(stats[kind]["ratio_db"])
                self.assertEqual(stats[kind]["zero_delta"], 1)
            self.assertEqual(stats["windows"], 7)
        self.assertEqual(stats["stereo"]["zero_reference"], 1)

    def test_sign_and_state(self):
        self.x[100, 1] = 0
        y = self.x.copy()
        y[100, 1] = -0.0
        a = self.fields.copy()
        a[6] = 0x80000000
        row = subject.history(2, (2, 96000, 64, 1), [(self.call(self.x), self.call(y, a))])
        self.assertEqual(row["fields"], {"rail": 1})
        self.assertEqual((row["state"], row["outputs"], row["changed_frames"]), (1, 1, 1))
        self.assertEqual((row["words"], row["signed_zeros"], row["numeric"]), (1, 1, 0))
        self.assertEqual(row["first"], [100, 1, "00000000", "80000000"])
        self.assertEqual(row["peak"], 0.0)

    def test_swapping_channels(self):
        stats = self.summary(self.x[:, ::-1])
        self.assertIsNone(stats["sum"]["ratio_db"])
        self.assertAlmostEqual(stats["difference"]["ratio_db"], 10 * math.log10(4))
        self.assertGreater(stats["stereo"]["rms_delta"], 0)
        self.assertGreater(stats["words"], 0)
        self.assertIsNotNone(stats["spectrum"]["ratio_db"])

    def test_spectrum_preserves_sign_invariance(self):
        stats = self.summary(-self.x)
        self.assertAlmostEqual(stats["stereo"]["ratio_db"], 10 * math.log10(4))
        self.assertIsNone(stats["spectrum"]["ratio_db"])
        self.assertEqual(stats["spectrum"]["zero_delta"], 1)
        self.assertAlmostEqual(stats["peak"]["max"], float(2 * np.abs(self.x).max()))

    def test_hann_and_parseval(self):
        self.x[-1] = 100
        y = 2 * self.x
        stats = self.summary(y)
        d = 10 * math.log10(2 / 5)
        for k in subject.SIGNALS:
            self.assertAlmostEqual(stats[k]["ratio_db"], d)
        # Independent time-domain sum, last sample does not fit into a complete window.
        times = 0
        w = np.hanning(1024)
        for index in range(0, 4096 - 1023, 512):
            block = self.x[index : index + 1024].astype("f8")
            times += np.square(w[:, None] * block).sum()
        squares = stats["spectrum"]["squares"]
        self.assertAlmostEqual(squares[0] / 1024, times, places=10)
        self.assertEqual(squares[1], 4 * squares[0])
        self.assertAlmostEqual(stats["stereo"]["rms_delta"], float(np.sqrt(np.mean(self.x.astype("f8") ** 2))))

    def test_bad_data(self):
        bad = self.x.copy()
        bad[29, 1] = float("nan")
        a = self.fields.copy()
        a[5] = 0x7F800000
        with self.assertRaisesRegex(ValueError, "Nonfinite stereo"):
            self.summary(bad)
        with self.assertRaisesRegex(ValueError, "Nonfinite status"):
            subject.exact_call(self.call(self.x), self.call(self.x, a))
        with self.assertRaisesRegex(ValueError, "Input mismatch"):
            subject.exact_call(self.call(self.x), self.call(self.x, event=b"different"))
        with self.assertRaisesRegex(ValueError, "Incomplete spectral"):
            subject.measure(self.x[:100], self.x[:100], True)


if __name__ == "__main__":
    unittest.main()
