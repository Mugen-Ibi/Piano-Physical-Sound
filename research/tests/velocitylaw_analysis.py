"""Self-contained R20a analyzer checks. No recording access or synthesizer."""
import json
from pathlib import Path
import sys
import tempfile
from unittest import TestCase, main, mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import velocitylaw as law


def artificial(key=69, gain=.25, start=.12):
    rate = 48000
    t = np.arange(rate*2)/rate - start
    f = 440*2**((key-69)/12)
    y = np.zeros_like(t)
    b = .00042
    for order, scale in enumerate((1., .5, .25, .125), 1):
        y += scale*np.sin(2*np.pi*order*f*np.sqrt((1+b*order*order)/(1+b))*t)
    x = gain*y*(t >= 0)*np.exp(-np.maximum(0, t))
    return rate, np.column_stack((x, -x))


def row(v, ref, test, pedal, ok=True):
    def features(level):
        return {'peak': level+4., 'level': level, 'high2': level*.4, 'high4': level*.7}
    return dict(v=v, ref=features(ref), test=features(test), pedal=pedal, good=ok, snr=[True, False])


class VelocityAnalysis(TestCase):
    def test_peak_level_and_partials(self):
        a, _, _ = law.observe(*artificial(), 69)
        b, _, _ = law.observe(*artificial(gain=.5), 69)
        for metric in ('level', 'peak'):
            self.assertAlmostEqual(b[metric]-a[metric], 20*np.log10(2), places=5)
        self.assertLess(abs(a['pitch']), .1)
        self.assertAlmostEqual(a['h2']-a['h1'], -20*np.log10(2), places=2)
        self.assertAlmostEqual(b['high2'], a['high2'], places=5)

    def test_gain_cancels_and_pedal_subgroup(self):
        a = {'P': row(10, -40, -65, False), 'F': row(100, -26, -45, False)}
        b = {'P': row(5, -41, -64, True), 'F': row(93, -25, -44, False)}
        table = law.pair_table({60: a, 63: b}, 'dev')['P-F']
        self.assertEqual(table['all']['level_span'], dict(mae=5, bias=5, n=2))
        self.assertEqual(table['matched']['peak_span']['mae'], 6)
        self.assertAlmostEqual(table['per10']['high2']['mae'], 0)
        self.assertNotIn('high4', table['per10'])

    def test_wrong_order_and_missing_pair(self):
        a = {'P': row(101, -40, -65, True), 'F': row(100, -26, -45, True)}
        with self.assertRaises(ValueError):
            law.pair_table({60: a}, 'dev')
        self.assertFalse(law.pair_table({60: {'P': a['P']}, 63: {'F': a['F']}}, 'dev'))

    def test_partials_count_strikes_equally(self):
        x = law.errors([{'h1': np.float64(5), 'h2': np.float64(-5)}, {'h1': np.float64(1)}])
        self.assertEqual(x['partial_mae']['mae'], 3)
        self.assertEqual(x['h2']['n'], 1)

    def test_common_partial_mask_and_reference_guard(self):
        ref = dict(h1=-3., h2=-12., erb=np.array([-9., -10.]))
        def run(test):
            return dict(split='dev', rows=[dict(name='test', key=60, role='P', ref=ref, test=test)])
        a, b = run(dict(h1=-8., h2=-13.)), run(dict(h1=-2.))
        stats = law.paired(a, b)['test']['partial']
        self.assertEqual(stats['interval'], [-4., -4.])
        self.assertEqual(stats['keys'], 1)
        b['rows'][0]['ref'] = dict(ref, h1=-4.)
        with self.assertRaises(ValueError):
            law.paired(a, b)

    def test_split_checked_before_midi(self):
        with self.assertRaises(ValueError):
            list(law.maps_notes('reserve'))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(law.ms.maps, 'ROOT', Path(tmp)):
            names = ['MAPS_ISOL_NO_P_S0_M%d_ENSTDkCl.mid' % k for k in (60, 61, 62)]
            manifest = json.dumps(dict.fromkeys(names, 'unused'))
            (Path(tmp)/'key.json').write_text(manifest, encoding='utf8')
            expected = {'key': law.sha256(manifest.encode()).hexdigest()}
            with mock.patch.dict(law.ms.EXPECTED, expected):
                for i, split in enumerate(('dev', 'check')):
                    with mock.patch.object(law.fs, 'sha', return_value='wrong') as read:
                        with self.assertRaisesRegex(ValueError, 'MIDI hash'):
                            list(law.maps_notes(split))
                        read.assert_called_once_with(Path(tmp)/'key'/names[i])


if __name__ == '__main__':
    main()
