
"""Synthetic MAPS-like MIDI and probes. No archive, recorded piano or network required."""
from pathlib import Path
from tempfile import TemporaryDirectory
import struct
import sys
import unittest

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import maps_notes as sources
import maps_study as study


def midi(payload=b''):
    events = bytes.fromhex('00 ff5103 07a120 00 b0407f 8458 904568 60 804540 60 b04000 00 b04000')
    data = events + payload + bytes.fromhex('00 ff2f00')
    return b'MThd' + struct.pack('>I3H', 6, 0, 1, 480) + b'MTrk' + struct.pack('>I', len(data)) + data


def trial(split='dev'):
    notes, pedal = study.parse(midi())
    return study.Performance('key', 'diagnostic', 'ST', split, notes, pedal, {'mid': 'm', 'wav': 'w'})


class Selection(unittest.TestCase):
    def test_ranges(self):
        for p, q in [*sources.REGIONS.values(), (sources.CENTRAL, sources.SIZE)]:
            self.assertTrue(sources.authorized(p, q))
            self.assertTrue(sources.authorized(p+1, q-1))
            self.assertFalse(sources.authorized(p, q+1))
            self.assertFalse(sources.authorized(p-1, q))
        self.assertFalse(sources.authorized(0, sources.SIZE))
        self.assertFalse(sources.authorized(500_000_000, 500_000_001))
        stream = sources.Selection(b'fake', *sources.REGIONS['key'], False)
        stream.seek(500_000_000)
        with self.assertRaises(ValueError):
            stream.read(1)

    def test_events(self):
        perf = trial()
        self.assertAlmostEqual(perf.notes[0][0], .625)
        self.assertAlmostEqual(perf.notes[0][1], .725)
        self.assertEqual(perf.notes[0][2:], (69, 104))
        self.assertTrue(perf.pressed)
        self.assertAlmostEqual(perf.stop, .825)
        perf.pedal = [(1., 0)]
        self.assertFalse(perf.pressed)
        self.assertAlmostEqual(perf.stop, .725)
        for data in (midi()[:-1], midi(b'\x00\x90\x40\x50'), midi(b'\x00\xff\x51\x03\x04\xad\x00')):
            with self.assertRaises(ValueError):
                study.parse(data)

    def test_split(self):
        self.assertEqual(study.partition([60]*15), 'dev')
        self.assertEqual(study.partition([61]), 'check')
        self.assertEqual(study.partition([62]), 'reserve')
        self.assertEqual(study.partition([22, 72, 64]), study.partition([64, 22, 72]))
        with self.assertRaises(ValueError):
            study.analyze(Path('does-not-exist.wav'), trial('reserve'))

    def test_constant_latency_and_level(self):
        rate = 44100
        t = np.arange(rate*3)/rate
        results = []
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'s.wav'
            for lag, level in ((.0, .5), (.02, .1), (.08, .1)):
                u = np.maximum(t-.625-lag, 0.)
                y = level*np.sin(2*np.pi*440*u)*np.exp(-u*5)
                wavfile.write(path, rate, np.column_stack((y, .7*y)).astype('float32'))
                results.append(study.analyze(path, trial()))
        d = study.compare(trial(), *results[:2])
        self.assertEqual(d['flags'], [])
        self.assertAlmostEqual(d['offsets_ms'][1]-d['offsets_ms'][0], 20, delta=2)
        self.assertLess(d['delta']['envelope_mae'], .02)
        self.assertAlmostEqual(d['delta']['off_320'], 0., delta=.02)
        self.assertIn('offset', study.compare(trial(), results[2], results[1])['flags'])


if __name__ == '__main__':
    unittest.main()
