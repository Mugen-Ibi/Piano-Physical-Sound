"""Small deterministic checks independent of the stored R41d histories."""
import unittest

import numpy as np

from .roots import reference
from .study import END, position, row, signal


class Guard(unittest.TestCase):
    def test_roots(self):
        # F = (2 - F)^2, decreasing until 2 N. The smaller root is 1 N.
        rows = np.zeros((4, 14), np.float32)
        rows[0, :7] = [.002, .002, .002, .01, 1., 2., 0.]
        rows[1, :7] = [.5, .5, .000001, .01, 1., 2., 0.]
        rows[2, :7] = [-.002, .002, .002, .01, 1., 2., 0.]
        np.testing.assert_allclose(reference(rows), [1., 950., 0., 0.], atol=1.e-7, rtol=0.)

    def test_different_active(self):
        x = np.zeros((5, 14), np.float32)
        y = x.copy()
        x[1:4, 3] = y[2:4, 3] = .001
        x[1, 0] = 5
        x[1:4, 7] = [1., 2., 10.]
        y[3, 0] = 2
        r = row(x, y, 99)
        self.assertEqual(r["fields"]["free"]["maximum"], 2)
        self.assertEqual(r["first_over_N"]["1"], 2)
        self.assertIsNone(r["first_over_N"]["10"])
        self.assertEqual(r["active_first"], 1)
        self.assertEqual(r["same_input_diff_force"]["maximum"], 2)
        self.assertEqual(r["positive_different"], 3)

    def test_coordinates(self):
        self.assertEqual(position(257), [257, 2, 0])
        self.assertEqual(position(END - 1), [END - 1, 127, 256])
        self.assertEqual(position(END), [END, None, 0])
        x = np.array([[0., 0.], [.5, 1.]])
        self.assertIsNone(signal(x, x)["db"])
        self.assertAlmostEqual(signal(x, -x)["db"], 6.020599913)
        self.assertEqual(signal(x, -x)["frame"], 1)
