"""R27 tests. Only constructed signals and engine-log fixtures."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import articulation as a


class Articulation(unittest.TestCase):
    def test_partition_before_io(self):
        row = dict(style='RE', id='MAPS_ISOL_RE_F_S1_M72_ENSTDkCl', keys=[72]*15)
        a.allowed(row, 'dev')
        with patch.object(a.fs, 'sha', side_effect=AssertionError('unapproved file operation')):
            for invalid, split in [(row, 'check'), (row, 'reserve'), (dict(row, keys=[74]*15), 'dev'),
                                   (dict(row, id='../'+row['id']), 'dev'), (dict(row, style='NO'), 'dev')]:
                with self.assertRaises(ValueError):
                    a.performance(invalid, split)

    def test_independent_edge(self):
        for rate in (44100, 48000):
            origin = .5
            t = np.arange(rate)/rate
            for d in (-.013, .0, .011):
                x = np.where(t >= origin+d, 1., 0.)
                pair = np.stack([x, -x], axis=1)
                lag, contrast = a.edge(rate, pair, origin)
                self.assertAlmostEqual(lag, 1000*d)
                self.assertGreater(contrast, 20.)
                with self.assertRaises(ValueError):
                    a.edge(rate, pair, 0.)

    def test_pressure_integral(self):
        notes = [(.5, .6, 72, 56)]
        data = 'note 72 56 1 0.001\nforce 0 0 1 0\nforce 1 24 .5 .0001\nforce 2 48 -.5 0\n'
        m, = a.contact(data, notes)
        self.assertEqual(m['reversal_ms'], 2/48)
        self.assertEqual(m['episodes'], 1)
        self.assertEqual(m['impulse'], .0015)
        self.assertAlmostEqual(m['center_ms'], (5/3)/48)
        self.assertEqual(m['first_ms'], 1/48)
        for broken in ('', data.replace('24', '23'), data.replace('48', '-1'), data.replace('-.5', 'nan')):
            with self.assertRaises(ValueError):
                a.contact(broken, notes)

    def test_window_energy_and_gain(self):
        for rate in (44100, 48000):
            t = np.arange(rate)/rate
            x = np.stack((np.sin(t*2*np.pi*2000), np.cos(t*2*np.pi*2000)), axis=1)
            z = a.spectrum(rate, x, .5, 40, 168)
            self.assertAlmostEqual(z.sum(), .5, places=6)
            f = a.features(z, a.masks(90)['frame'])
            g = a.features(4*z, a.masks(90)['frame'])
            self.assertAlmostEqual(g['level']-f['level'], 6.0205999133)
            for k in ('top', 'concentration', 'fixed'):
                self.assertAlmostEqual(f[k], g[k])
            self.assertLess(f['fixed'], 1e-6)
            with self.assertRaises(ValueError):
                a.spectrum(rate, x, .05, -100, -60)

    def test_local_shape_and_line_diagnostics_differ(self):
        mask = a.masks(96)['frame']
        self.assertGreater(mask.sum(), 500)
        for freq, fraction in [(1488, 1.), (1504, 0.)]:
            m = a.features((a.FREQ == freq).astype(float), mask)
            self.assertEqual(m['fixed'], fraction)
            self.assertEqual(m['top'], 1.)
            self.assertAlmostEqual(m['concentration'], 10*np.log10(mask.sum()))
        self.assertEqual(a.features(np.ones(len(mask)), mask)['concentration'], 0.)
        self.assertFalse(a.masks(96)['outside'][np.argmin(abs(a.FREQ-2093))])
        self.assertTrue(a.masks(96)['outside'][np.argmin(abs(a.FREQ-1500))])

    def test_no_future_leak(self):
        p = a.ms.Performance('key', 'test', 'ST', 'dev', [(.5, .55, 72, 56)], [], {})
        x = np.zeros((48000, 2))
        x[24000:30000] = np.cos(.3*np.arange(6000))[:, None]
        y = a.extract(48000, x, p, 0.)
        self.assertEqual(y['events'][0]['pre']['frame']['level'], -150.)
        x[500] = np.nan
        with self.assertRaises(ValueError):
            a.extract(48000, x, p, 0.)

    def test_pre_onset_floor_and_one_attack_control(self):
        def reading(bed, before, pre):
            return dict(bed=dict(air=bed), events=[{
                'before': dict(air=dict(level=before)), 'pre': dict(air=dict(level=pre))}])
        p = a.ms.Performance('key', 'test', 'NO', 'dev', [(0, 0, 72, 56)], [], {})
        d = a.aggregate(p, [reading(-55., -75., -40.), reading(-100., -125., -62.)])
        m, err = d['initial', 'pre', 'air', 'all', 'lead']
        self.assertEqual(m.tolist(), [15., 0.])
        self.assertEqual(err.tolist(), [0., 15.])

    def test_short_pre_roll_is_unknown(self):
        t = np.arange(125000)/50000
        x = np.stack([np.sin(2*np.pi*2100*t)]*2, axis=1)
        r = a.field_features(50000, x, 96, .01)
        self.assertFalse(np.isfinite(r['bed']['frame']))
        self.assertLess(abs(r['events'][0]['body']['frame']['level']), .02)
        self.assertLess(r['events'][0]['body']['outside']['level'], -45.)

    def test_reference_mask_and_equal_key_weights(self):
        def make(values):
            return dict(bed=dict(air=-45.), events=[dict(attack=dict(air=dict(level=v))) for v in values])
        p = a.ms.Performance('key', 'test', 'RE', 'dev', [(0, 0, 72, 56)]*3, [], {})
        d = a.aggregate(p, [make(x) for x in ([-30, -36, -34], [-30, -20, -38], [-30, -60, -32])])
        name = ('early', 'attack', 'air', 'snr', 'level')
        self.assertEqual(d[name][1].tolist(), [0., 4., 2.])
        y = (d[name][0], np.array([0., 2., 5.]))
        m = a.summarize({name: [(72, d[name]), (72, d[name]), (75, y)]})['/'.join(name)]
        self.assertEqual(m['keys'], 2)
        self.assertEqual(m['key_delta'], [.5])
        self.assertEqual(m['improved_keys'], [1])


if __name__ == '__main__':
    unittest.main()
