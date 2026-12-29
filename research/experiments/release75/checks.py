"""Sanity checks independent of the development recordings."""
import unittest

import numpy as np

from .shape import shape


class ShapeTests(unittest.TestCase):
    def test_fall(self):
        for rate in (44100, 48000):
            t = np.arange(rate) / rate
            carrier = np.sin(2 * np.pi * 440 * t) + .4 * np.sin(2 * np.pi * 1320 * t)
            for slope in (0, 40, 100):
                signal = carrier * 10 ** (-slope * np.maximum(t - .3, 0) / 20)
                for short in (False, True):
                    y = np.column_stack([signal, -signal])
                    result = shape(rate, y, .3, 69, short)
                    self.assertAlmostEqual(result['drop'], slope * .05, delta=.01)
                    self.assertAlmostEqual(result['tilt'], 0, delta=.01)
                    expected = max(-32, -slope * (.35 if short else .4))
                    self.assertAlmostEqual(result['at400'], expected, delta=.1)

    def test_short(self):
        with self.assertRaises(ValueError):
            shape(48000, np.zeros((1000, 2)), .1, 61)


if __name__ == '__main__':
    unittest.main()
