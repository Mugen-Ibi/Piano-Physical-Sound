"""Synthetic controls for the R19 sub-band diagnostics."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import multiplet as m


def stereo(y):
    return y[:, None]*np.array([1., .75j])


class Lines(unittest.TestCase):
    def test_doublet(self):
        t = m.TIME
        for gap in (.62, 1.4, 3.3):
            y = stereo(np.exp(-2*t) + .35*np.exp((-.8+2j*np.pi*gap)*t))
            self.assertAlmostEqual(m.doublet(y), gap, places=5)
            self.assertAlmostEqual(m.doublet(y[:, ::-1]*.001), gap, places=5)

    def test_not_doublet(self):
        t = m.TIME
        for y in [np.exp(-t), np.exp(-t)+.5*np.exp(-3*t),
                  np.exp((-1.5+2j*np.pi)*t+1j*np.pi*t**2),
                  np.exp(-t+3j*np.exp(-2*t)), np.exp(-t)+.2*np.exp((-.7+1j)*t)]:
            self.assertEqual(m.doublet(stereo(y)), 0)

    def test_exponential(self):
        result = m.descriptors(stereo(np.exp((-2+2j*np.pi)*m.TIME)), 440.)
        np.testing.assert_allclose(result[[0, 1, 2, 5, 6]], 0, atol=1e-10)
        self.assertAlmostEqual(result[3], -40*(m.TIME[20:30].mean()-m.TIME[:5].mean())/np.log(10))

    def test_carrier(self):
        for rate in (44100, 48000):
            t = np.arange(2*rate)/rate
            y = np.exp(-t)*np.cos(2*np.pi*440*t)+.3*np.exp(-t)*np.cos(2*np.pi*441.2*t+.15)
            signal = m.demod(rate, np.column_stack((y, -y)), np.array([439.5]), 440.)
            self.assertAlmostEqual(m.doublet(signal[0]), 1.2, places=4)

    def test_noise(self):
        rng = np.random.default_rng(1919)
        t = m.TIME
        z = stereo(np.exp(-1.2*t)+.3*np.exp((-.7+2j*np.pi*1.25)*t))
        z += .005*(rng.normal(size=z.shape)+1j*rng.normal(size=z.shape))
        self.assertAlmostEqual(m.doublet(z), 1.25, delta=.02)
        self.assertEqual(m.doublet(rng.normal(size=z.shape).astype(complex)), 0.)

    def test_selection(self):
        f = np.array([440., 880., 1320.])
        signal = np.stack([stereo(np.exp(-m.TIME))*scale for scale in (1., .1, .01)])
        ref = f, signal, np.array([-80., -50., -40.])
        faint = signal.copy()
        faint[1] *= .001
        result = m.compare([ref, ref, (f, faint, ref[2])])
        self.assertEqual(result['partials'][2].shape, (3, 1))
        self.assertNotIn('common', result)
        self.assertNotIn('snr20', result)
        self.assertAlmostEqual(result['partials'][0][0, -1], 0.)

    def test_channels(self):
        f = np.array([200., 400.])
        signal = np.stack([stereo(np.exp(-m.TIME)), stereo(np.exp(-2*m.TIME))])
        ref = f, signal, np.array([np.nan]*2)
        probe = m.compare([ref, ref, ref], channels=True)
        self.assertEqual(probe['left'][2].shape, probe['partials'][2].shape)
        np.testing.assert_allclose(probe['mono'][0], probe['partials'][0], atol=1e-8)

    def test_paired(self):
        f = np.array([200., 400.])
        signal = np.stack([stereo(np.exp(-m.TIME)), stereo(np.exp(-2*m.TIME))])
        ref = f, signal, np.array([np.nan]*2)
        result = m.compare([ref, ref, ref])['partials']
        self.assertGreater(result[0][0, -1], 0.)
        summary = m.describe([(57, 32, result), (57, 76, result), (60, 76, result)])
        self.assertEqual(summary['drift_cent']['keys'], 2)
        self.assertEqual(summary['movement_cent']['interval'], [0., 0.])


if __name__ == '__main__':
    unittest.main()
