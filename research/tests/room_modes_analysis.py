"""Independent checks on path interpolation, feedback, stability and readout."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import room_modes as r


class Scattering(unittest.TestCase):
    def test_physical_delay(self):
        grid = np.array([0., 1., 200., 2500., 5000.])
        for rate in (44100, 48000, 96000):
            net = r.Network()
            y = r.paths(net, rate, grid)
            self.assertTrue(np.allclose(y[0], 1))
            self.assertTrue(np.allclose(abs(y[:, 0])[:, None], abs(y), atol=1.e-12))
            # At DC the path LP adds 0.42/0.58 samples (48 kHz).
            delay = (-np.angle(y[1])/(2*np.pi))*48000
            self.assertTrue(np.allclose(delay, np.array(r.LENGTHS)+.42/.58, rtol=1.e-9))

    def test_direct_simulation(self):
        # This time recurrence has neither a matrix solver nor interpolation.
        # For the 48 kHz network a tapped path has an exact integer delay.
        grid = np.array([0., 123., 694., 1170., 2894., 8000., 13143.])
        expected = r.transfer(r.Network(), 48000, grid)
        size = 60000
        i = np.arange(8)
        h = np.zeros((size, 2))
        past = np.zeros((size, 8))
        low = np.zeros(8)
        for t in range(size):
            low += .58*(past[t-np.array(r.LENGTHS), i]-low)
            past[t] = .753*(low.sum()*.25-low)
            if t == 0:
                past[t, ::2] += [-1, 1, -1, 1]
            h[t] = (low[0]+low[3]-low[5]+low[6], low[1]-low[2]+low[4]+low[7])
        test = (.086*1.30)*np.exp((-2j*np.pi/48000)*grid[:, None]*np.arange(size))@h
        np.testing.assert_allclose(expected[:, :, 0], test, rtol=0, atol=1.e-4)
        self.assertTrue((h[:821] == 0).all())
        np.testing.assert_allclose(h[821], [-.58, 0.])

    def test_orthogonal_ports(self):
        order = (-2, 3, 6, -7, -4, 8, -1, 5)
        for g in (.3, .74, .9):
            net = r.Network('port', order=order, direct=g)
            a, c = net.matrices()
            s = np.sqrt(1-g*g)
            # Undo the normalization in the direct and injection paths.
            scatter = np.block([[a/.753, s*r.BASIS], [c/.753*(2*g/s), g*np.eye(2)]])
            np.testing.assert_allclose(scatter.T@scatter, np.eye(10), atol=1.e-14)
            # Lossless, unequal paths: reflected + direct is paraunitary.
            d = np.exp(1j*np.random.default_rng(28).uniform(0, 2*np.pi, (70, 8)))/.753
            h = g*(np.eye(2)+r.transfer(net, 48000, np.arange(len(d)), d))
            np.testing.assert_allclose(r.norm2(h), 1., atol=5.e-8)
            for y in h:
                np.testing.assert_allclose(y.conj().T@y, np.eye(2), atol=1.e-12)

    def test_passivity_and_norm(self):
        grid = np.linspace(0., 12000., 250)
        for mode, g in (('house', 1.), ('walsh', 1.), ('port', .83)):
            net = r.Network(mode=mode, direct=g, t60=.7)
            a, c = net.matrices()
            self.assertLess(np.linalg.norm(a, 2), 1.)
            h = r.transfer(net, 48000, grid)
            sv = np.linalg.svd(h, compute_uv=False)
            np.testing.assert_allclose(r.norm2(h), sv[:, 0]**2, atol=1.e-12)
            if mode == 'port':
                self.assertLess(np.max(r.norm2(g*(r.I2+h))), 1.)
            self.assertLess(r.describe(h)['mid']['flatness_db'], 0.)

    def test_rotate(self):
        order = (3, -8, -1, 5, -4, -7, 6, 2)
        a, c = r.Network('rotate', order, turn=43.).matrices()
        np.testing.assert_allclose(a.T@a, r.I8*.753**2, atol=1.e-15)
        np.testing.assert_array_equal(c, r.OUTPUT)
        b, _ = r.Network('rotate', order).matrices()
        np.testing.assert_array_equal(b, r.Network().matrices()[0])

    def test_invalid(self):
        for config in [dict(order=(1,)*8), dict(mode='x'), dict(t60=-.4),
                       dict(mode='port'), dict(direct=0), dict(lengths=(0,)*8),
                       dict(mode='rotate'), dict(turn=45)]:
            with self.assertRaises(ValueError):
                r.Network(**config).matrices()
        with self.assertRaises(ValueError):
            r.paths(r.Network(), 44100, [24000.])


if __name__ == '__main__':
    unittest.main()
