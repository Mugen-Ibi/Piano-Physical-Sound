"""Order counterbalancing and integrity checks using synthetic signals only."""
import csv
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.io import wavfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'research/tools'))
import maps_pilot as m
import eartrial as e


class ReversedPilot(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.one, self.two = self.root/'one', self.root/'two'
        a, b = self.root/'a.wav', self.root/'b.wav'
        rng = np.random.default_rng(189)
        for path in (a, b):
            wavfile.write(path, 48000, rng.normal(0, .05, (96000, 2)).astype('f'))
        entries = [dict(unit=str(i), kind='target' if i < 4 else 'positive', stratum=str(i),
                        real=str(a), synth=str(b), real_start=.1*i, synth_start=.12*i)
                   for i in range(5)]
        e.build(self.one/'task', 'pilot', m.FMT, entries, {})
        m.reverse(self.one/'task', self.two/'task')

    @staticmethod
    def trials(folder):
        return e.read_json(folder/'task/private/key.json')['trials']

    def test_perfect_swap(self):
        def files(folder):
            result = {}
            for label, item in self.trials(folder).items():
                f = folder/'task/public'/(label+'.wav')
                rate, audio = wavfile.read(f)
                self.assertEqual(rate, 48000)
                self.assertEqual(f.stat().st_size, 672044)
                self.assertEqual(audio.shape, (168000, 2))
                self.assertFalse(audio[72000:96000].any())
                result[item['unit']] = (item['correct'], audio[:72000], audio[96000:])
            return result
        first, second = map(files, (self.one, self.two))
        self.assertEqual(set(first), set(second))
        for unit, (letter, a, b) in first.items():
            other, x, y = second[unit]
            self.assertNotEqual(letter, other)
            self.assertTrue(np.array_equal(a, y))
            self.assertTrue(np.array_equal(b, x))
        with self.assertRaises(FileExistsError):
            m.reverse(self.one/'task', self.two/'task')

    def answer(self, folder, session):
        items = self.trials(folder)
        responses = folder/'task/responses.csv'
        rows = e.rows(responses, e.FIELDS)
        for row in rows:
            item = items[row['trial']]
            correct = item['correct']
            row.update(session=session, choice=[correct, 'A', 'B', {'A':'B', 'B':'A'}[correct],
                                               correct][int(item['unit'])], comment='scripted')
        with responses.open('w', newline='', encoding='utf8') as dest:
            writer = csv.DictWriter(dest, e.FIELDS)
            writer.writeheader()
            writer.writerows(rows)

    def test_count_choices(self):
        with self.assertRaises(ValueError):
            m.compare(self.one, self.two)
        self.answer(self.one, 'x')
        self.answer(self.two, 'x')
        with self.assertRaises(ValueError):
            m.compare(self.one, self.two)
        self.answer(self.two, 'y')
        self.assertEqual(m.compare(self.one, self.two),
                         dict(target=dict(both_right=1, both_wrong=1, same_position_A=1, same_position_B=1),
                              positive=dict(both_right=1)))
        (self.two/'task/public/001.wav').write_bytes(b'changed')
        with self.assertRaises(ValueError):
            m.compare(self.one, self.two)

    def test_no_other_split(self):
        for split in ('check', 'reserve'):
            with self.assertRaises(ValueError):
                m.select(dict(split=split, options=[], rows=[]))
        with self.assertRaises(ValueError):
            m.select(dict(split='dev', options=[], rows=[]))

    def test_mutation(self):
        (self.one/'task/private/key.json').write_bytes(b'{}')
        with self.assertRaises(ValueError):
            m.reverse(self.one/'task', self.root/'bad')


if __name__ == '__main__':
    unittest.main()
