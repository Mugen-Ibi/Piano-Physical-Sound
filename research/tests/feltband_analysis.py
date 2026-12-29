"""Unit checks for research/tools/feltband.py. Does not require any recordings."""
from pathlib import Path
import json
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import feltband as f


def tone(rate, noise=0.):
    # Inverted stereo, 4% of power above 4 kHz relative to the fundamental.
    t = np.arange(round(1.*rate))/rate
    x = np.where(t >= .50, .4*np.cos(2*np.pi*500*t)+.08*np.cos(2*np.pi*5000*t), 0.)
    x += noise*np.cos(2*np.pi*5200*t)
    return np.array([x, -x]).T


class Feltband(unittest.TestCase):
    def test_development_selection(self):
        # A fake manifest covers other styles and both excluded key residues.
        # Reject even a preflight hash of any excluded file.
        names = (f'MAPS_ISOL_{style}_P_S0_M{key}_ENSTDkCl.{ext}'
                 for style in ('NO', 'ST', 'RE') for key in (60, 61, 62)
                 for ext in ('mid', 'wav'))
        manifest = json.dumps({name: 'stub' for name in names})
        expected = f.ms.maps.ROOT/'key'/'MAPS_ISOL_NO_P_S0_M60_ENSTDkCl.mid'

        def probe(path):
            self.assertEqual(path, expected)
            return b'stub'

        with patch.object(Path, 'read_text', return_value=manifest), \
             patch.object(Path, 'read_bytes', probe), \
             patch.dict(f.ms.EXPECTED, key=f.sha256(manifest.encode()).hexdigest()), \
             patch.object(f.fs, 'sha', lambda path: probe(path).decode()), \
             patch.object(f.ms, 'parse', return_value=([(1., 2., 60, 32)], [])):
            self.assertEqual([n.path for n in f.dev_maps()], [expected.with_suffix('.wav')])
        with patch.object(f.fs, 'entries', return_value=()), \
             patch.object(f, 'dev_maps', side_effect=AssertionError):
            self.assertEqual(list(f.entries('check')), [])

    def test_band_and_alignment(self):
        for rate in (32000, 44100, 48000, 96000):
            for start in (None, .50):
                d, mask = f.features(rate, tone(rate), start)
                self.assertAlmostEqual(d['high4'], 10*np.log10(.04/1.04), delta=.02)
                self.assertAlmostEqual(d['center'], np.log2((500+5000*.04)/1.04), delta=.01)
                self.assertTrue(all(mask))

    def test_background(self):
        _, mask = f.features(48000, tone(48000, .05))
        self.assertFalse(any(mask))
        with self.assertRaises(ValueError):
            f.features(48000, np.zeros((50000, 2)))

    def test_pedal_mismatch(self):
        from types import SimpleNamespace
        rows = []
        for vel, role, pedal in [(32, 'P', False), (110, 'F', True)]:
            note = f.Note('MAPS', 48, vel, role, Path('.'), 'a', SimpleNamespace(pressed=pedal))
            desc = dict(high2=-40., high4=-50., level=vel*.25)
            rows.append((note, desc, desc, [True, True]))
        stats = f.compare(rows)['PF']
        self.assertIn('high2_snr', stats)
        self.assertNotIn('high2_matched', stats)
        self.assertNotIn('high4_per10', stats)

    def test_dynamics(self):
        a = f.Note('x', 48, 32, 'P', Path('.'), 'a')
        b = f.Note('x', 48, 116, 'F', Path('.'), 'b')
        def desc(level, high):
            return dict(high4=high, high2=high, level=level, erb=np.array([high, -high]))
        rows = [(a, desc(-50, -40), desc(-60, -35), [True, False]),
                (b, desc(-30, -20), desc(-30, -20), [True, True])]
        table = f.compare(rows)
        self.assertEqual(table['all']['high4_snr'], [0, 0, 1])
        self.assertEqual(table['PF']['high4'], [5, -5, 1])
        self.assertEqual(table['PF']['erb'], [5, 0, 1])
        self.assertEqual(table['PF']['high2_per10_snr'], [5, -5, 1])
        self.assertNotIn('high4_snr', table['PF'])
        self.assertNotIn('PM', table)
        self.assertNotIn('MF', table)
        with self.assertRaises(ValueError):
            f.compare(rows+rows)
        with self.assertRaises(ValueError):
            list(f.entries('unavailable'))


if __name__ == '__main__':
    unittest.main()
