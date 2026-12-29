"""Synthetic checks for retrospective held-note diagnostics."""
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import held_floor as hf
import floor_report as fr


class HeldFloor(unittest.TestCase):
    def test_power(self):
        for rate in [44100, 48000, 96000]:
            t = np.arange(rate//2)/rate
            p = .02*np.cos(2*np.pi*68*t)
            q = .008*np.sin(2*np.pi*6000*t)
            frames = np.stack([np.stack((p+q, p+q), axis=1), np.stack((p, -p), axis=1)])
            full, erb = hf.features(frames, rate)
            np.testing.assert_allclose(full, [[.000232, .0002, .000032], [.0002, .0002, 0]], atol=1.e-10)
            np.testing.assert_allclose(erb.sum(axis=1), full[:, 0], atol=1.e-10)

    def test_proxy(self):
        a = np.array([90., 6., 3., 0., 5., 1., 9., 7.])
        p = hf.proxy(a)
        np.testing.assert_allclose(p, 10*np.log10([90., 2., 5., 6.5]))
        with self.assertRaises(ValueError):
            hf.proxy(a[:-1])
        y = np.arange(480000)[:, None]
        for (a, b), x in zip(hf.LOW, hf.slices(y, 48000, 500, hf.LOW), strict=True):
            self.assertEqual(x.shape, (8, 48*(b-a), 1))
            self.assertEqual(x[0, 0, 0], 500+48*a)
            self.assertEqual(x[1, 0, 0], 480000-48*3600)
            self.assertLess(x[-1, -1, 0], 480000-48*99)
        with self.assertRaises(ValueError):
            list(hf.slices(y[:249600], 48000, 0, hf.fs.WINDOWS))

    def test_origin_and_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'probe.wav'
            rate = 48000
            t = np.arange(10*rate)/rate
            x = .12*np.cos(2*np.pi*350*t)*np.exp(-1.1*t)
            x[t < .04] = 0
            x += 1.e-6*np.sin(2*np.pi*76*t)
            wavfile.write(path, rate, np.column_stack((x, -.75*x)).astype('float32'))
            ref = hf.fs.analyze(*hf.fs.read(path))
            row = dict(source=hf.fs.sha(path), ref_onset=ref['onset'], ref_dbfs=ref['level_dbfs'],
                       ref_db=ref['envelope'], synth=hf.fs.sha(path), synth_onset=ref['onset'],
                       test_db=ref['envelope'])
            length, a, b, _ = hf.source_features(path, row)
            self.assertEqual(length, 10)
            c, d = hf.rendering(path, row)
            np.testing.assert_allclose(c, a[:, 0], atol=1.e-8)
            np.testing.assert_allclose(d, b[:, 0], atol=1.e-8)
            self.assertGreater(a[-1, 0, 0]-a[-1, -1, 0], 30.)
            with self.assertRaises(ValueError):
                hf.read_verified(path, '0'*64)
            with self.assertRaises(ValueError):
                hf.source_features(path, dict(row, ref_onset=0))

    def test_missing_and_balanced_weight(self):
        errors = np.array([[[10, 99, 20]], [[1., 2, 3]], [[9., 6, 9]]])
        r = np.ones((3, 3))
        mask = np.array([[True, False, False], [True, True, True], [False]*3])
        result = fr.gated_erb(errors, r, mask)
        self.assertEqual(result['n'], 2)
        self.assertEqual(result['n_bins'], 4)
        self.assertEqual(result['mae'], [6.])
        self.assertEqual(fr.gated_erb(errors, r, ~np.ones_like(mask)), {'n': 0})

    def test_common_selector(self):
        data = np.full((2, 7, 4, 3), -48.)
        bands = np.full((2, 7, 4, 40), -70.)
        data[:, :, 0] = -38
        data[1, :, 0] = -39
        bands[:, :, 0] = -61
        bands[0, :, 0] = -60
        model = np.stack((data[:, :, 0]+3., data[:, :, 0]-40.), axis=1)
        synth = np.stack((bands[:, :, 0]+3., bands[:, :, 0]-40.), axis=1)
        synth[0, 0, 4, :] += 4
        z = fr.stratum(data, model, bands, synth, [10, 15])
        self.assertEqual(z['late']['10']['full']['n'], 1)
        self.assertEqual(z['late']['10']['erb']['n'], 1)
        self.assertEqual(z['late']['10']['erb']['mae'], [4., 0.])
        self.assertEqual(z['late']['15']['full'], {'n': 0})
        self.assertEqual(z['late']['all']['full']['n'], 2)

    def test_key_resampling(self):
        rows = np.array([[8., -1.], [-1., 8.], [6., 3.], [-3., 6.], [1., 90.]])
        keys = np.array([31, 31, 32, 32, 33])
        group = np.ones(5, dtype=bool)
        valid = keys < 33
        q = fr.cluster(rows, valid, keys, group, draws=500)
        self.assertEqual(q['keys'], [31, 32])
        self.assertEqual(q['strikes'], 4)
        self.assertEqual(q['change_95'], [[0., 0.]])
        self.assertLess(q['valid'], q['draws'])
        self.assertEqual(fr.cluster(rows, valid, keys, ~valid)['strikes'], 0)


if __name__ == '__main__':
    unittest.main()
