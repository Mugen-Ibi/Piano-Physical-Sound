"""Paired MAPS comparison without acoustic assets."""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import maps_compare as mc


def event(i, k):
    return dict(id=str(i), keys=[k], pedal=False, style='NO', velocities=[30+i],
                midi='m', real='r', synth='s', flags=[], noise=-60, active_frames=2,
                reference_release=[-25]*5, offsets_ms=[0, 0], early_dbfs=[-16, -17],
                delta=dict(attack=-3., off_320=2.))


class MapsChange(unittest.TestCase):
    def setUp(self):
        self.old = dict(engine='a', split='dev', groups=['key'], version=1, options=[],
                        rows=[event(1, 30), event(2, 30), event(3, 33)])
        self.new = copy.deepcopy(self.old)
        self.new.update(engine='b', style=None)
        self.new['rows'][0]['delta']['attack'] = 0.
        self.new['rows'][0]['flags'].append('offset')
        self.new['rows'][1]['delta']['attack'] = 4.
        self.new['rows'].reverse()

    def test_keys_and_flags(self):
        obj = mc.compare(self.old, self.new)
        self.assertEqual(obj, mc.compare(self.old, self.new))
        x = obj['results']['NO']
        self.assertEqual(x, obj['results']['NO-up'])
        self.assertEqual(x['flagged'], 1)
        self.assertEqual(x['all']['attack']['n'], 3)
        self.assertEqual(x['all']['attack']['keys'], 2)
        self.assertEqual(x['all']['attack']['change'], -.666667)
        self.assertEqual(x['all']['attack']['ci95'], [-1., 0.])
        self.assertEqual(x['unflagged']['attack']['change'], .5)
        self.assertEqual(x['unflagged']['attack']['n'], 2)
        self.old['rows'][1]['flags'] = ['offset']
        self.assertEqual(mc.compare(self.old, self.new)['results']['NO']['unflagged']['attack']['n'], 1)

    def test_no_unpaired_data(self):
        for change in [dict(real='other'), dict(midi='other'), dict(active_frames=3),
                       dict(offsets_ms=[1, 0]), dict(reference_release=[]), dict(delta={}),
                       dict(delta={'off_320': 1.}), dict(noise=-22), dict(id='0'),
                       dict(keys=[32]), dict(delta={'attack': float('inf'), 'off_320': 0})]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                obj = copy.deepcopy(self.new)
                obj['rows'][0].update(change)
                mc.compare(self.old, obj)
        for change in [dict(style='ST'), dict(groups=['random']), dict(split='reserve'),
                       dict(rows=self.new['rows'][:2]), dict(rows=self.new['rows']*2)]:
            with self.assertRaises(ValueError):
                mc.compare(self.old, dict(self.new, **change))

    def test_empty_subsets(self):
        for r in self.new['rows']:
            r['flags'] = ['offset']
        self.assertEqual(mc.compare(self.old, self.new)['results']['NO']['unflagged'], {})


if __name__ == '__main__':
    unittest.main()
