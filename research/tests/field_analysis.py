
"""Reproducible signal and pairing tests; no real piano audio needed."""
from copy import deepcopy
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import field_compare as compare
import field_study as field


def tone(fs, frequency=418, right=.5, phase=.23):
    t = np.arange(3*fs)/fs
    a = np.maximum(t-.16, 0.)
    gain = (1-np.exp(-a*700))*np.exp(-a)
    return np.column_stack((np.sin(2*np.pi*frequency*a),
                            right*np.sin(2*np.pi*frequency*a + phase)))*gain[:, None]


class FieldStudy(unittest.TestCase):
    def test_scale(self):
        fs = 48000
        original = tone(fs)
        a = field.analyze(fs, original)
        b = field.analyze(fs, -.125*original)
        diff = field.compare(a, b)
        self.assertAlmostEqual(diff.pop('level'), 20*np.log10(.125), places=6)
        self.assertIn('end_snr10', diff)
        self.assertLess(max(map(abs, diff.values())), 1e-7)
        self.assertAlmostEqual(a['onset'], .16, delta=.001)
        self.assertAlmostEqual(a['center'][1], 418, delta=.1)
        self.assertAlmostEqual(a['envelope'][5], -1.34*20*np.log10(np.e), delta=.11)

    def test_spatial(self):
        fs = 44100
        x = tone(fs)
        a, b = (field.analyze(fs, m) for m in (x, x[:, ::-1]))
        d = field.compare(a, b)
        self.assertAlmostEqual(d['balance_mae'], 40*np.log10(2), delta=.01)
        self.assertAlmostEqual(d['width_mae'], 0, places=7)
        self.assertAlmostEqual(d['quadrature_mae'], 2*np.sin(.23), delta=.001)
        self.assertLess(d['mean_erb_mae'], 1e-7)

    def test_noise_gate_and_format(self):
        x = tone(48000)[7500:]
        a = field.analyze(48000, x)
        self.assertNotIn('end_snr10', field.compare(a, a))
        for sig in (x[:, 0], x[:8000], np.zeros_like(x), x*np.nan):
            with self.assertRaises(ValueError):
                field.align(48000, sig)

    def test_filter_conservation(self):
        for fs in (44100, 48000, 96000, 192000):
            _, hz, erb, bands = field.bank(round(.123*fs), fs)
            for matrix in (erb, bands):
                np.testing.assert_allclose(np.asarray(matrix.sum(axis=0)).ravel(),
                                           (hz >= 20) & (hz < 16000), atol=1e-12)
                self.assertGreaterEqual(matrix.data.min(), -1e-12)
        diff = field.compare(field.analyze(96000, tone(96000)), field.analyze(44100, tone(44100)))
        self.assertLess(diff['body_erb_mae'], .05)


class FieldCompare(unittest.TestCase):
    def setUp(self):
        rows = []
        for k, v, d in [(49, 30, 2), (49, 90, 6), (96, 85, 3)]:
            unit = f'{k}-{v}'
            rows.append(dict(instrument='A', key=k, velocity=v, source=unit+'r', synth=unit+'s',
                             ref_onset=.1, ref_dbfs=-35, ref_db=[0., -4.], background_dbfs=None,
                             delta=dict(level=d+30, body_high=d, beat=-d)))
        self.first = dict(version=1, split='mock', count=3, windows_ms=[], bands_hz=[], rows=rows,
                          engine='test', options=[])
        self.second = deepcopy(self.first)
        for entry in self.second['rows']:
            entry['delta']['beat'] = 0
            entry['delta']['level'] = 4
        self.second['rows'].reverse()

    def test_paired(self):
        result = compare.build(self.first, self.second)['results']['A']['all']
        self.assertEqual(result['beat']['keys'], 2)
        self.assertEqual(result['beat']['n'], 3)
        self.assertEqual(result['beat']['ci95'], [-4., -3.])
        self.assertEqual(result['dynamic_span']['mae'], [4., 0.])
        self.assertIsNone(result['dynamic_span']['ci95'])
        self.assertNotIn('level', result)
        self.assertEqual(result, compare.build(self.first, self.second)['results']['A']['all'])

    def test_immutable(self):
        bad = [dict(ref_onset=.2), dict(source='other'), dict(delta=dict(beat=0)),
               dict(delta=dict(level=0., body_high=float('inf'), beat=0)), dict(key=12)]
        for change in bad:
            other = deepcopy(self.second)
            other['rows'][0].update(change)
            with self.assertRaises(ValueError):
                compare.build(self.first, other)
        self.second['rows'][-1] = self.second['rows'][1]
        with self.assertRaises(ValueError):
            compare.build(self.first, self.second)


if __name__ == '__main__':
    unittest.main()
