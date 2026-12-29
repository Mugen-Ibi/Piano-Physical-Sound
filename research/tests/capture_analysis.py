"""Exercise original gestures, detection, hashing and rehearsal separation offline."""
from collections import Counter
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import capture_plan as c
import maps_study


class Capture(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.candidate = self.base/'stub.bin'
        self.candidate.write_bytes(b'stub')

    def test_bank(self):
        names = ['A', 'B', 'C', 'D']
        probes = c.probes(123251, names)
        self.assertEqual(probes, c.probes(123251, names))
        self.assertNotEqual(probes, c.probes(123252, names))
        self.assertEqual(len(probes), 744)
        self.assertEqual(len({p['midi_sha256'] for p in probes}), 744)
        targets = [r for r in probes if r['kind'] == 'target']
        for cell in c.ear.CELLS:
            units = [r for r in targets if r['stratum'] == cell]
            self.assertEqual(Counter(r['instrument'] for r in units), Counter(dict.fromkeys(names, 4)))
            self.assertEqual(len({r['key'] for r in units}), 16)
        # Cross-read with an independent parser, then compare all scheduled events.
        for p in probes:
            notes, pedals = maps_study.parse(c.midi(p['events']))
            family, register, dynamic = p['stratum'].split('-')
            lo, hi = c.PITCH[register]
            self.assertLessEqual(lo, p['key'])
            self.assertLessEqual(p['key'], hi)
            self.assertTrue(any(t == .6 and k == p['key'] and v == p['velocity'] for t, _, k, v in notes))
            self.assertEqual(bool(pedals), family == 'pedal')
            low, high = c.DYNAMIC[dynamic]
            self.assertTrue(all(21 <= k <= 108 and low <= v <= high and t < e for t, e, k, v in notes))
            if family == 'repeat':
                self.assertTrue(3 <= len(notes) <= 6)
                self.assertEqual(len({k for _, _, k, _ in notes}), 1)
                self.assertTrue(all(a[1] < b[0] for a, b in zip(notes, notes[1:])))
            if family == 'poly':
                self.assertEqual({t for t, *_ in notes}, {.6})
                self.assertGreater(len(notes), 1)
            if family == 'pedal':
                self.assertTrue(.6 < pedals[0][0] < min(e for _, e, *_ in notes))
                self.assertGreater(pedals[1][0], max(e for _, e, *_ in notes))
                self.assertEqual([v for _, v in pedals], [127, 0])
            if family == 'release':
                self.assertLessEqual(p['key'], 87)
                self.assertLess(notes[0][1], 1.4)
            if family == 'single':
                self.assertGreater(notes[0][1], 3.1)
            else:
                self.assertLess(max(e for _, e, *_ in notes), 2.5)

    def test_provenance(self):
        with self.assertRaises(ValueError):
            c.probes(23, ['same', 'SAME'])
        path = self.base/'dry'
        key = c.create(path, ['one'], self.candidate)
        self.assertTrue(c.checked(path, self.candidate)['practice'])
        with self.assertRaisesRegex(ValueError, 'rehearsal'):
            c.manifest(path, self.candidate, self.candidate, self.base/'unused.csv', key)
        (path/'midi/u0001.mid').write_bytes(b'corrupt')
        with self.assertRaisesRegex(ValueError, 'MIDI'):
            c.checked(path, self.candidate)
        self.candidate.write_bytes(b'other')
        with self.assertRaisesRegex(ValueError, 'candidate'):
            c.checked(path, self.candidate)

    def signal(self, delay=63):
        n = c.LEAD + delay*c.SR//1000
        t = np.arange(c.SR*4)
        rng = np.random.default_rng(42)
        return (rng.normal(scale=1.e-4, size=(len(t), 2)) +
                (.5*np.sin(2*np.pi*627*t/c.SR)*(t >= n))[:, None]*np.array([1., .4])).astype('f')

    def test_timing(self):
        path = self.base/'test.wav'
        x = self.signal()
        wavfile.write(path, c.SR, x)
        self.assertAlmostEqual(c.origin(path, c.LEAD)/c.SR, .663, delta=.001)
        for sr, y in ((44100, x), (c.SR, x[:, 0]), (c.SR, x[:c.SR*2]), (c.SR, x*3),
                      (c.SR, np.zeros_like(x)), (c.SR, np.repeat(x[:, :1], 2, axis=1))):
            wavfile.write(path, sr, y)
            with self.assertRaises(ValueError):
                c.origin(path, c.LEAD)

    def test_manifest_item(self):
        for side in ('real', 'synth'):
            (self.base/side).mkdir()
        record, synth = (self.base/s/'u0011.wav' for s in ('real', 'synth'))
        wavfile.write(record, c.SR, self.signal(45))
        wavfile.write(synth, c.SR, self.signal(0)*.56)
        take = dict(instrument='M', group='take-x', rights_id='rights', provenance_id='p',
                    expected_frame=str(c.LEAD), real_sha256=c.digest(record))
        item = dict(unit='u0011', stratum='single-low-pp', kind='target', instrument='M')
        hashes = {item['unit']: c.digest(synth)}
        seen = set()
        row = c.prepare_row(self.base, item, take, hashes, seen)
        self.assertEqual(set(row), set(c.MANIFEST))
        self.assertAlmostEqual(float(row['real_start'])-float(row['synth_start']), .045, delta=.001)
        with self.assertRaisesRegex(ValueError, 'reused'):
            c.prepare_row(self.base, item, take, hashes, seen)
        with self.assertRaisesRegex(ValueError, 'changed'):
            c.prepare_row(self.base, item, dict(take, real_sha256='bad'), hashes, set())
        with self.assertRaisesRegex(ValueError, 'provenance'):
            c.prepare_row(self.base, item, dict(take, rights_id=''), hashes, set())


if __name__ == '__main__':
    unittest.main()
