"""Integrity and alert thresholds for the transfer cohorts, using synthetic rows."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import cohort_report as cohort


class Cohort(unittest.TestCase):
    def test_alerts_are_one_sided_and_strict(self):
        stats = {k: {'change': v} for k, v in cohort.THRESHOLDS.items()}
        self.assertEqual(cohort.alarms({'all': stats}), {'all': []})
        stats['late']['change'] += .0001
        stats['end']['change'] = -1.5
        self.assertEqual(cohort.alarms({'mid': stats}), {'mid': ['late']})
        del stats['end']
        with self.assertRaises(ValueError):
            cohort.alarms({'all': stats})

    def test_sequence_not_lexical(self):
        files = [dict(key=k, velocity=v, sha256='0'*64) for k in cohort.KEYS for v in cohort.VELOCITIES]
        with tempfile.TemporaryDirectory() as tmp:
            for number, group in ((9, files[:32]), (10, files[32:])):
                p = Path(tmp)/f'block-{number}.json'
                p.write_text(json.dumps(dict(block=number, files=group, packed_sha256='b'*64)))
            rows, blocks = cohort.archive_index(Path(tmp))
            self.assertEqual(rows, files)
            self.assertEqual([z['n'] for z in blocks], [32, 848])
            p.write_text(json.dumps(dict(block=10, files=files[31:], packed_sha256='b'*64)))
            with self.assertRaises(ValueError):
                cohort.archive_index(Path(tmp))

    def test_render_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'108-12.wav'
            p.write_bytes(b'unit')
            data = dict(key=108, velocity=12, sha256='0'*64)
            d = hashlib.sha256(p.read_bytes()).hexdigest()
            row = dict(key=108, velocity=12, instrument='BiVib', source='0'*64, synth=d, delta=dict(late=.1))
            source = dict(split='b1', count=1, rows=[row])
            self.assertEqual(cohort.check_units(source, [data], p.parent), cohort.ordered([d]))
            p.write_bytes(b'unitx')
            with self.assertRaises(ValueError):
                cohort.check_units(source, [data], p.parent)
            row['source'] = '1'*64
            with self.assertRaises(ValueError):
                cohort.check_units(source, [data])

    def test_order_and_missing(self):
        a, b = 'a'*64, 'b'*64
        self.assertNotEqual(cohort.ordered([a, b]), cohort.ordered([b, a]))
        for ids in ([], ['a'*63], ['g'*64]):
            with self.assertRaises(ValueError):
                cohort.ordered(ids)


if __name__ == '__main__':
    unittest.main()
