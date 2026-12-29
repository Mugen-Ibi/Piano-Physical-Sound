"""R26 data separation, signal and eligibility tests. No recordings required."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import paired_pedal as pp
import low_modes as lm


class PairedPedal(unittest.TestCase):
    def test_split(self):
        rate = 44100
        for length in (rate*5, rate*5//2):
            silence = np.zeros(rate, np.int16)
            a = np.full(length, 20000, np.int16)
            b = -a
            test = np.concatenate((silence, a, silence, a//4, silence, b, silence))
            dry, wet = pp.split_examples(rate, test)
            np.testing.assert_array_equal(dry, a/32768.)
            np.testing.assert_array_equal(wet, b/32768.)
            with self.assertRaises(ValueError):
                pp.split_examples(rate, test[:-3])
            with self.assertRaises(ValueError):
                pp.split_examples(rate, test[:, None])
            with self.assertRaises(ValueError):
                pp.split_examples(rate, test.astype(np.int32))
            test[-1] = 1
            with self.assertRaises(ValueError):
                pp.split_examples(rate, test)

    def test_pressure_and_mask(self):
        for rate in (44100, 48000, 96000):
            for n in (rate//2, rate):
                t = np.arange(n)/rate
                x = np.sin(2*np.pi*440*t)+.1*np.cos(2*np.pi*110*t)
                p = pp.power(x, rate)
                hz = np.arange(len(p))
                out = pp.parts(hz, 440, .0002, 1.)
                a = pp.readout(p, out, .5, (hz >= 40) & (hz < 2500), hz)
                self.assertAlmostEqual(a['on'], 0., places=6)
                self.assertAlmostEqual(a['off'], -20., places=5)
                self.assertAlmostEqual(a['ratio'], 10*np.log10(.01/1.01), places=5)
                self.assertAlmostEqual(sum(10**(v/10) for v in a['bands']), .01, places=6)
                self.assertFalse(out[431] or out[449])
                self.assertTrue(out[430] and out[450])
        m = pp.parts(np.arange(2501), 440, .003, 1.)
        self.assertFalse(m[round(1760*np.sqrt(1.048/1.003))])
        self.assertTrue(m[1760])
        with self.assertRaises(ValueError):
            pp.parts(np.arange(1000), 0, 0, 1.)

    def test_tone(self):
        rate = 44100
        t = np.arange(rate*4)/rate
        x = sum(np.sin(2*np.pi*440*n*np.sqrt((1+.0003*n*n)/1.0003)*t)/n for n in range(1, 7))
        wave = np.r_[np.zeros(rate//2), (x+.1*np.cos(2*np.pi*70*t))*np.exp(-1.1*t)]
        a = pp.measure(rate, wave, 69)
        b = pp.measure(rate, .1*wave, 69)
        self.assertIsNotNone(a['noise'])
        self.assertAlmostEqual(a['level']-b['level'], 20, places=6)
        self.assertAlmostEqual(a['pitch'], 440, delta=.05)
        self.assertAlmostEqual(a['B'], .0003, delta=.00001)
        self.assertAlmostEqual(a['data']['110-1110']['off'], b['data']['110-1110']['off'], places=6)
        self.assertAlmostEqual(a['data']['110-1110']['off']-a['data']['1110-2110']['off'],
                               20*1.1/np.log(10), delta=.01)
        with self.assertRaises(ValueError):
            pp.measure(rate, np.zeros(rate*3), 69)
        with self.assertRaises(ValueError):
            pp.measure(rate, wave, 82)

    def test_pairs(self):
        def example(a, bg=-40, short=False):
            data = {k: dict.fromkeys(pp.PROBES, a) for k in (['110-1110'] if short else ['110-1110', '3110-4110'])}
            return dict(data=data, noise={'off': bg} if bg is not None else None)
        aa = dict(key=36, real=[example(-30, short=True), example(-18)], model=[example(-25), example(-20)])
        bb = dict(key=48, real=[example(-31), example(-23, None)], model=[example(-32), example(-22)])
        by = pp.comparisons([aa, bb])
        self.assertEqual(by['3110-4110']['all']['keys'], [48])
        self.assertNotIn('clear', by['3110-4110'])
        x = by['110-1110']
        self.assertEqual(x['clear']['keys'], [36])
        self.assertEqual(x['clear']['mae'][0], 7)
        self.assertEqual(x['all']['dry_mae'][0], 3)
        self.assertEqual(x['all']['wet_mae'][0], 1.5)
        self.assertEqual(x['all']['mae'][0], 4.5)


class LowModes(unittest.TestCase):
    def test_stereo(self):
        for rate in (44100, 48000, 96000):
            t = np.arange(rate//2)/rate
            x = np.cos(2*np.pi*60*t)
            y = np.cos(2*np.pi*134*t)
            for left, right in [(x, x), (x, -x)]:
                bins, bands = lm.pressure(np.array([left, right]).T, rate)
                self.assertEqual(lm.HERTZ[np.argmax(bins)], 60)
                np.testing.assert_allclose(bands, [.5, 0, 0, .5], atol=1.e-7)
            _, bands = lm.pressure(np.array([x, .5*y]).T, rate)
            np.testing.assert_allclose(bands, [.25, 0, .0625, .3125], atol=1.e-7)

    def test_level_and_selection(self):
        rate = 48000
        t = np.arange(rate*2)/rate
        x = np.sin(2*np.pi*65*t)*np.exp(-.7*t)
        y = np.stack((x, .6*x), axis=1)
        a = lm.measure(rate, y, .15)
        b = lm.measure(rate, .3*y, .15)
        np.testing.assert_allclose(a['bands'], b['bands'], atol=.001)
        self.assertIsNone(lm.measure(rate, y, .035)['noise'])
        self.assertAlmostEqual(a['level']-b['level'], -20*np.log10(.3), places=4)
        a['noise'] = [-100]*len(lm.EDGES)
        b['noise'] = None
        rows = [dict(instrument='test', real=u, model=v, flags=flags)
                for u, v, flags in [(a, b, []), (a, b, ['delay']), (b, a, [])]]
        q = lm.summarize(rows)['test']
        self.assertEqual(q['all']['windows']['110-1110'][-1]['n'], 3)
        self.assertEqual(q['clean']['windows']['110-1110'][-1]['n'], 1)
        self.assertIsNone(q['clean']['windows']['110-1110'][1])
        with self.assertRaises(ValueError):
            lm.measure(rate, np.zeros_like(y), .2)


if __name__ == '__main__':
    unittest.main()
