"""Signal invariants, noise masking, and paired measurement integrity."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import band_decay as bd


def tone(rate=48000, length=.62, slope=6):
    t = np.maximum(0, np.arange(round(rate*length))/rate-.13)
    x = np.exp(-slope*t)*np.sin(2*np.pi*5100*t)
    return np.column_stack([x, -x])


class BandDecay(unittest.TestCase):
    def test_level_independent_and_stereo(self):
        y = tone()
        ref = bd.measure(48000, y, .13)
        quiet = bd.measure(48000, y*.012, .13)
        np.testing.assert_allclose(ref['level'], quiet['level'], rtol=0, atol=.0001)
        self.assertGreater(ref['level'][1][3], -1)
        self.assertLess(ref['level'][1][2], -80)
        self.assertLess(ref['level'][3][3]-ref['level'][1][3], -11)

    def test_rate_invariance(self):
        values = []
        for rate in (44100, 48000, 96000):
            t = bd.measure(rate, tone(rate), .13)
            values.append(t['level'][3][3]-t['level'][1][3])
        np.testing.assert_allclose(values, [values[0]]*3, atol=.01)

    def test_short_preroll_is_not_zero_noise(self):
        wave = tone()[round(.11*48000):]
        ref = bd.measure(48000, wave, .02)
        self.assertIsNone(ref['background'])
        info = bd.summarize([dict(real=ref, old=ref, new=ref)])['4000-8000']
        self.assertEqual(info['slope_both_above']['n'], 0)
        self.assertEqual(info['slope']['n'], 1)
        self.assertEqual(info['slope']['old_mae'], 0)

    def test_only_reference_selects_pairs(self):
        ref = bd.measure(48000, tone(), .13)
        old = bd.measure(48000, tone(slope=10), .13)
        old['background'] = [0]*5
        new = bd.measure(48000, tone(slope=6.1), .13)
        info = bd.summarize([dict(real=ref, old=old, new=new)])['4000-8000']
        self.assertEqual(info['slope_both_above']['n'], 1)
        self.assertLess(info['slope_both_above']['change'], -7)
        ref['background'] = [0]*5
        info = bd.summarize([dict(real=ref, old=old, new=new)])['4000-8000']
        self.assertEqual(info['slope_late_above']['n'], 0)
        self.assertEqual(info['slope']['n'], 1)

    def test_reject_invalid_signals(self):
        invalid = tone()
        invalid[7000, 0] = np.nan
        for bad in (tone(length=.48), tone()[:, 0], tone()*0, invalid):
            with self.assertRaises(ValueError):
                bd.measure(48000, bad, .13)

    def test_reject_bad_pairs(self):
        row = dict(instrument='P', key=28, velocity=76, source='a',
                   synth='b', ref_onset=.1, synth_onset=0)
        data = dict(version=1, engine='c', split='dev', options=[], rows=[row])
        with tempfile.TemporaryDirectory() as path, patch.object(
            bd.field, 'entries', return_value=[('P', 28, 76, Path('p.wav'), None)]
        ):
            src, dest = Path(path)/'a', Path(path)/'b'
            src.mkdir()
            dest.mkdir()
            (src/'field.json').write_text(json.dumps(data), encoding='utf8')
            for change in [dict(split='check'), dict(rows=[]), dict(rows=[row, row]),
                           dict(rows=[dict(row, source='d')]), dict(rows=[dict(row, ref_onset=0)]),
                           dict(options=['--room', '0'])]:
                (dest/'field.json').write_text(json.dumps(data | change), encoding='utf8')
                with self.assertRaises(ValueError):
                    bd.paired(src, dest)


if __name__ == '__main__':
    unittest.main()
