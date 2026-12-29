"""R28 reporter tests. Synthetic arrays and report rows only."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
from unittest import TestCase, main, mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'research/tools'))
import command_law as c


def report(gain=0., scale=1.):
    rows = []
    for key in range(21, 109):
        for i, v in enumerate(c.COMMANDS):
            rows.append(dict(instrument='BiVib', key=key, velocity=v, source='ref', synth='synth',
                             ref_dbfs=-52.+gain+2*i, ref_db=[i, 0, -2, -3, -5, -6, -8],
                             test_db=[2*i, 0, -3, -4, -7, -8, -9], ref_onset=.03,
                             background_dbfs=None, delta=dict(level=scale*i, body_high=.4*i)))
    return dict(split='b1', version=c.fs.VERSION, windows_ms=c.fs.WINDOWS, engine='test',
                options=[], bands_hz=c.fs.BANDS.tolist(), count=len(rows), rows=rows)


def samples(gain=1.):
    rate = 48000
    rng = np.random.default_rng(72)
    t = np.arange(rate)/rate
    z = (t > .2)*np.sin(2*np.pi*440*t)*.1
    early = np.column_stack([z, -z])+rng.normal(size=(rate, 2))*.001
    late = rng.normal(size=(rate*2, 2))*.001
    return rate, gain*early, gain*late, .2, 69


class CommandAnalysis(TestCase):
    def test_moved_builder_patch_is_read_only_and_checked(self):
        code = ('std::array<float, 128> hammerSpeeds(int key) {\n'
                '    std::array<float, 128> table{};\n    return table;\n}')
        header = '// fixture\n'
        with tempfile.TemporaryDirectory(dir='.') as folder:
            path = Path(folder).resolve().relative_to(Path.cwd())/'new/action.cpp'
            path.parent.mkdir()
            path.write_text(code+'\n')
            with self.assertRaisesRegex(ValueError, 'changed'):
                c.portable_patch(path, header)
            with (mock.patch.object(c, 'BUILDER_SHA', c.sha256(code.encode()).hexdigest()),
                  mock.patch.object(c, 'RESERVE_SHA', c.sha256(header.encode()).hexdigest())):
                diff = c.portable_patch(path, header)
                self.assertIn('+++ b/'+path.with_name('rd28_work.h').as_posix(), diff)
                self.assertIn('applyWorkReserve(key, table);', diff)
                self.assertEqual(path.read_text(), code+'\n')
                with self.assertRaises(ValueError):
                    c.portable_patch(path.resolve(), header)
                path.with_name('rd28_work.h').touch()
                with self.assertRaises(ValueError):
                    c.portable_patch(path, header)

    def test_gain_and_window(self):
        x = c.b1_table(report())
        y = c.b1_table(report(scale=.5))
        both = [x, y, [34, 35], 12, 111]
        body = c.b1_contrast(*both, 1)
        self.assertEqual(body['levels'].tolist(), [18., 27., 22.5])
        self.assertEqual(body['ci95'], [-4.5, -4.5])
        self.assertEqual(c.b1_contrast(*both, 0)['levels'].tolist(), [27., 45., 40.5])
        combo = c.b1_contrast(*both, 'first200')['levels']
        self.assertAlmostEqual(combo[0], 18+10*np.log10(.1*10**.9+.9))
        self.assertAlmostEqual(combo[1], 27+10*np.log10(.1*10**1.8+.9))
        raised = [c.b1_table(report(7., scale)) for scale in (1., .5)]
        got = c.b1_contrast(*raised, *both[2:], 1)
        self.assertEqual(c.compact(got), c.compact(body))
        x[34, 23]['test_db'][0] = -10.
        counts = c.step_directions(x, y, [34])
        np.testing.assert_array_equal(counts[:, 0], [0, 1, 0])

    def test_exclude_other_sources_before_read(self):
        bad = report()
        bad['split'] = 'other'
        with mock.patch.object(c.fs, 'sha') as sha:
            with self.assertRaisesRegex(ValueError, 'Expected B1'):
                c.audit_grand(bad)
            sha.assert_not_called()
        bad = report()
        bad['rows'][0]['velocity'] = 11
        with self.assertRaisesRegex(ValueError, 'complete grand'):
            c.b1_table(bad)

    def test_duplicate_and_changed_sources(self):
        x = report()
        y = deepcopy(x)
        y['rows'][0]['ref_dbfs'] += 1
        with self.assertRaisesRegex(ValueError, 'Inconsistent references'):
            c.b1_pair(x, y)
        y['rows'][0] = y['rows'][1]
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            c.b1_table(y)

    def test_direction_and_flat_counts(self):
        s = c.describe([(21, [-2., 3., .3]), (44, [.7, 2, 3])])
        self.assertEqual(s['flat_within_1'].tolist(), [1, 0, 1])
        self.assertEqual(s['reversed'].tolist(), [1, 0, 0])
        with self.assertRaises(ValueError):
            c.describe([(21, [1., 2., 3.]), (21, [1., 2., 3.])])
        with self.assertRaises(ValueError):
            c.describe([(21, [1., 2., np.nan])])

    def test_noise_and_harmonic_contrast(self):
        a = c.noise_features(*samples())
        b = c.noise_features(*samples(.25))
        np.testing.assert_allclose(a['margin'], b['margin'], atol=1e-7)
        self.assertAlmostEqual(a['level']-b['level'], 20*np.log10(4), places=6)
        self.assertGreater(a['harmonic_fraction'], .95)
        self.assertGreater(a['margin'][0], 30)
        self.assertLess(a['margin'][1], 1)
        rate, first, last, start, _ = samples()
        self.assertLess(c.noise_features(rate, first, last, start, 72)['harmonic_fraction'], .02)
        with self.assertRaises(ValueError):
            c.noise_features(rate, first, last*0, start, 69)

    def test_missing_noise_cells(self):
        with self.assertRaisesRegex(ValueError, 'Unpaired'):
            c.noise_summary([], report())

    def test_per_10_db_and_proxy(self):
        rec = report()
        samples = [dict(key=r['key'], velocity=r['velocity'], source=r['source'],
                        margin=[22., 11. if r['key'] < 76 else 4., 3.],
                        harmonic_fraction=.8, clipped=0, level=r['ref_dbfs'],
                        peak=r['ref_dbfs']+6., high2=r['ref_dbfs']/2)
                   for r in rec['rows']]
        result = c.response(samples, rec, report(scale=.5))
        all_keys = result['all']
        detail = all_keys['checks']
        self.assertEqual(detail['per10_clear']['n'], 55)
        self.assertNotIn('per10_clear', result['high']['checks'])
        self.assertEqual(detail['per10']['levels'][0], 5.)
        self.assertAlmostEqual(detail['per10']['levels'][1], 14/3)
        self.assertAlmostEqual(all_keys['stationary_gain_db'], 0)
        np.testing.assert_allclose(result['a4']['111'], [18., 27., 22.5])

    def test_pcd_input_identity(self):
        rows = [dict(id=i, reference={'dynamic_range_db': 2.}, wav_sha256='w', csv_sha256='c',
                     score_sha256='s', notes=3, frames=1, active_frames=1, clipped_overlaps=0,
                     candidate={'values': {'dynamic_range_db': 3.}}) for i in c.ensemble.SPLITS['dev']]
        x = dict(split='dev', pcd=dict(rows=rows, summary={}))
        y = deepcopy(x)
        self.assertEqual(c.pcd_pair(x, y)['rows'][0]['dynamic_range'], [2., 3., 3.])
        y['pcd']['rows'][0]['csv_sha256'] = 'x'
        with self.assertRaises(ValueError):
            c.pcd_pair(x, y)

    def test_actions_partition_before_midi(self):
        with self.assertRaises(ValueError):
            list(c.action_notes('reserve'))
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(c.ms.maps, 'ROOT', Path(tmp)):
            for style in ('NO', 'ST', 'RE'):
                names = [f'MAPS_ISOL_{style}_P_S0_M{k}_ENSTDkCl.mid' for k in (59, 60, 61)]
                manifest = json.dumps(dict.fromkeys(names, 'placeholder'))
                (Path(tmp)/'key.json').write_text(manifest, encoding='utf8')
                with mock.patch.dict(c.ms.EXPECTED, dict(key=c.sha256(manifest.encode()).hexdigest())):
                    for i, split in enumerate(('dev', 'check'), 1):
                        with mock.patch.object(c.fs, 'sha', return_value='wrong') as read:
                            with self.assertRaisesRegex(ValueError, 'Changed MIDI'):
                                list(c.action_notes(split))
                            read.assert_called_once_with(Path(tmp)/'key'/names[i])


if __name__ == '__main__':
    main()
