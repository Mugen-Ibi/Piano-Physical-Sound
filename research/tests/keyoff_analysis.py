"""Synthetic checks for keyoff.py. No local recordings needed."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'research/tools'))
import keyoff as ko
import maps_study as ms


class KeyoffAnalysis(unittest.TestCase):
    @staticmethod
    def stimulus(style='NO', key=60, split='dev'):
        return ms.Performance('key', 'dummy', style, split,
                              [(.5, 1.3, key, 67)], [], dict(wav='w', mid='m'))

    def test_sources(self):
        p = self.stimulus()
        row = dict(id=p.id, real='w', midi='m', style='NO', pedal=False)
        d = dict(split='dev', groups=['key'], rows=[row])
        self.assertEqual(ko.validate(d, {p.id: p}), {p.id: row})
        for change in [dict(split='check'), dict(split='reserve'), dict(groups=['key', 'random']),
                       dict(rows=[row, row]), dict(rows=[dict(row, real='wrong')])]:
            with self.assertRaises(ValueError):
                ko.validate(dict(d, **change), {p.id: p})
        for invalid in [self.stimulus(key=61), self.stimulus(key=62), self.stimulus(split='check')]:
            with self.assertRaises(ValueError):
                ko.validate(d, {p.id: invalid})

    def test_levels(self):
        rate = 48000
        ts = np.arange(rate*3) / rate
        tone = np.sin(2*np.pi*400*ts) * (ts > .5)
        tone[ts > 1.3] *= .1
        audio = np.column_stack((tone, -tone))
        a = ko.measure(rate, audio, self.stimulus(), 0, reference=True)
        b = ko.measure(rate, .07*audio, self.stimulus(), 0, reference=False)
        np.testing.assert_allclose(a['key_curve'], -20, atol=.4)
        np.testing.assert_allclose(a['key_curve'], b['key_curve'], atol=1e-6)
        bass = np.sin(2*np.pi*100*ts) * ((ts > 1.3) & (ts < 1.5))
        c = ko.measure(rate, audio+np.column_stack((bass, bass)), self.stimulus(), 0, reference=False)
        self.assertGreater(c['low']-a['low'], 25)

    def test_midi_jitter(self):
        rate = 48000
        ts = np.arange(3*rate) / rate
        notes = [(.5, .7, 60, 60), (1.4, 1.7, 60, 60)]
        tone = np.sin(2*np.pi*450*ts) * (((ts > .5) & (ts < .7)) | ((ts > 1.384) & (ts < 1.7)))
        delay, _ = ko.attack_proxy(np.column_stack((tone, tone)), rate, notes)
        self.assertAlmostEqual(delay[1]-delay[0], -16, delta=3)

    def test_rollup(self):
        rows = [dict(k=72, pedal=False, style='RE', id='trial_P_extra', delta=dict(test=v))
                for v in (-2, 4)]
        r = ko.summarize(rows)
        self.assertEqual(r['RE-up-P']['n'], 2)
        self.assertEqual(r['RE']['keys'], 1)
        self.assertAlmostEqual(r['RE-up-middle']['metrics']['test']['mae'], 3)

    def test_tail_spectrum(self):
        t = np.arange(5760) / 48000
        wave = np.sin(2*np.pi*370*t)
        tail = ko.tail_spectrum(np.column_stack((wave, -wave)), 48000, 370)
        self.assertAlmostEqual(tail['peak'], 370, delta=.4)
        self.assertGreater(tail['near_f0'], .99)
        self.assertIsNone(ko.tail_spectrum(np.zeros((5760, 2)), 48000, 370))

    def test_reflection(self):
        # At DC all delays have unity gain. The zero-sum input therefore
        # sees the eigenvalue -.753 and the two pickups receive opposite signs.
        dc, a, b = ko.baseline_reflection_db([0, 369.76, -369.76])
        self.assertAlmostEqual(dc, 20*np.log10(2*1.3*.086/1.753), places=9)
        self.assertAlmostEqual(a, b, places=9)

    def test_bad_signal(self):
        x = np.zeros((1000, 2))
        for y in (x, x[:, 0], x+np.nan):
            with self.assertRaises(ValueError):
                ko.measure(48000, y, self.stimulus(), 0, reference=False)


if __name__ == '__main__':
    unittest.main()
