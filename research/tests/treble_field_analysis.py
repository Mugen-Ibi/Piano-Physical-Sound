"""Scale, timing, stereo and eligibility controls. No real recordings."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import treble_field as tf


class TrebleField(unittest.TestCase):
    def test_pressure(self):
        for rate in (44100, 48000, 96000):
            t = np.arange(rate//5)/rate
            p = np.cos(2*np.pi*1760*t)
            q = np.sin(2*np.pi*600*t)
            for y in (np.array([p, -p]).T, np.array([p, p]).T):
                bands = tf.bands(y, rate, 93)
                self.assertAlmostEqual(bands[4], .5, places=6)
                self.assertAlmostEqual(bands[6], .5, places=6)
                self.assertLess(bands[3], 1.e-9)
            y = np.array([p, .5*q]).T
            bands = tf.bands(y, rate, 93)
            np.testing.assert_allclose(bands[[2, 3, 4, 6]], [.0625, .0625, .25, .3125], atol=1.e-6)

    def test_level_reference(self):
        rate = 48000
        t = np.arange(rate*3)/rate
        s = np.exp(-2*t)*np.cos(2*np.pi*600*t)
        x = np.array([s, .2*s]).T
        y, bg = tf.measure(rate, x, .14, 96, tf.TIMES)
        v, other = tf.measure(rate, .08*x, .14, 96, tf.TIMES)
        np.testing.assert_allclose(y, v, atol=1.e-7)
        np.testing.assert_allclose(bg, other, atol=1.e-7)
        self.assertAlmostEqual(y[2, 3]-y[5, 3], 2*.455*20/np.log(10), delta=.04)
        self.assertAlmostEqual(y[2, 2], y[2, 6], places=5)

    def test_mask(self):
        x = np.full((2, 7), -40.)
        x[0, 1] = -56.
        source = np.array([-49, -70, -65, -50, -51, -53, -52])
        one = tf.metrics(x, x+1, source, [])
        two = tf.metrics(x, x-1, None, [])
        flag = tf.metrics(x, x-3, source, ['offset'])
        self.assertEqual(one['valid'][0][:4], [False, False, True, True])
        self.assertEqual(one['valid'][1][:4], [False, True, True, True])
        self.assertFalse(np.any(two['valid']))
        self.assertFalse(np.any(flag['valid']))
        rows = [dict(flags=o, **data) for data, o in ((one, []), (two, []), (flag, ['offset']))]
        self.assertEqual(tf.quantify(rows, 'clean')['below']['0']['bias'], 1.)
        self.assertEqual(tf.quantify(rows, 'unknown')['below']['0']['bias'], -1.)
        self.assertEqual(tf.quantify(rows, 'all')['below']['0']['n'], 3)

    def test_rejected(self):
        with self.assertRaises(ValueError):
            tf.bands(np.zeros((4000, 2)), 48000, 88)
        with self.assertRaises(ValueError):
            tf.bands(np.zeros((4000, 1)), 48000, 90)
        with self.assertRaises(ValueError):
            tf.measure(48000, np.zeros((48000, 2)), .2, 90, tf.TIMES[:1])
        with self.assertRaises(ValueError):
            tf.measure(48000, np.ones((48000, 2)), np.inf, 90, tf.TIMES[:1])


if __name__ == '__main__':
    unittest.main()
