"""R41m. A one-strike edit cannot move another event or affect the past."""

import unittest

import numpy as np

from . import sensitivity as study


class Verify(unittest.TestCase):
    def test_one_parameter_only(self):
        for s in study.designs():
            for n in (1, 64, 127):
                for step in (-1, 1):
                    old = study.events(s, n, 0, 0)
                    new = study.events(s, n, n, step)
                    self.assertEqual(len(old), len(new))
                    moved = [i for i, (a, b) in enumerate(zip(old, new, strict=True)) if a != b]
                    self.assertEqual(len(moved), 1)
                    i = moved[0]
                    self.assertEqual(new[i], study.native.Event.parameter(0, "brightness", study.VALUES[step]))
                    self.assertEqual(new[i + 1], study.native.Event.on(0, s.key, n))
                    self.assertEqual(new[i + 2], study.native.Event.parameter(0, "brightness", 1.0))
                    after = n % 127 + 1
                    self.assertEqual(study.events(s, after, n, step), study.events(s, after, 0, 0))

    def test_design(self):
        seq = list(study.designs())
        self.assertEqual(len(seq), len(set(seq)))
        self.assertEqual(len(seq), 78)
        for width in (1, 2):
            self.assertEqual({s.gap for s in seq if s.width == width and s.key == 53}, set(study.GAPS))
            self.assertEqual(sum(s.anchor for s in seq if s.width == width), 4)
        self.assertEqual(sum(len(s.targets()) * 2 for s in seq), 424)

    def test_after(self):
        s = study.Setup(1, 53, 257)
        a = np.zeros((s.frames, 2), dtype=np.float32)
        b = a.copy()
        b[-2048, 1] = 0.5
        res = study.analyze(a, b, s, 127)
        self.assertIsNone(res["growth"])
        self.assertEqual(res["strike_peak"], 0)
        self.assertEqual(res["later"], 0.5)
        self.assertEqual(res["peaks"], [0.0] * 127 + [0.5])
        self.assertEqual(res["squares"][-1], [0.0, 0.25, 0.25])
        self.assertEqual(res["first_over"], [s.frames - 2048] * 4)
        b[0, 1] = -0.0
        with self.assertRaisesRegex(ValueError, "prefix"):
            study.analyze(a, b, s, 2)


if __name__ == "__main__":
    unittest.main()
