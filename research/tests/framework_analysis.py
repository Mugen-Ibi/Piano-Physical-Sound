"""A07 compatibility, provenance and optional live library/CLI comparisons."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import wave

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from research.framework import pcm, provenance
from research.framework.native import Engine, Event, Library
from research.framework.render import Batch, frame_at, options_to_parameters, schedule


class FormatTests(unittest.TestCase):
    def test_scalar_sequence(self):
        noise, end = pcm._dither(1027, 13579)
        state = 13579
        def next_value():
            nonlocal state
            state = (state * 1664525 + 1013904223) % 2**32
            return np.float32((state >> 8) / 16777216.)
        ref = [next_value() - next_value() for _ in range(1027)]
        np.testing.assert_array_equal(noise, ref)
        self.assertEqual(state, end)
        self.assertFalse(noise.flags.writeable)

    def test_riff_digest_and_chunk_boundary(self):
        n = pcm._CHUNK//2 + 99
        x = np.linspace(-.99, .99, 2*n, dtype=np.float32).reshape(n, 2)
        q = pcm.quantize(x)
        expected = io.BytesIO()
        with wave.open(expected, 'wb') as f:
            f.setparams((2, 3, 48000, n, 'NONE', 'not compressed'))
            f.writeframes(q.view(np.uint8).reshape(-1, 4)[:, :3].tobytes())
        self.assertEqual(pcm.digest(q), hashlib.sha256(expected.getvalue()).hexdigest())
        all_dither, _ = pcm._dither(pcm._CHUNK, 13579)
        _, phase = pcm._dither(pcm._CHUNK - 10, 13579)
        overlap, _ = pcm._dither(10 + 198, phase)
        np.testing.assert_array_equal(all_dither[-10:], overlap[:10])
        ref = np.rint(x.ravel()[-208:] * np.float32(8388607) + overlap)
        np.testing.assert_array_equal(q.ravel()[-208:], ref)

    def test_malformed_output(self):
        for x in (np.zeros((10, 1), 'f'), np.zeros((10, 2)), np.full((2, 2), np.nan, 'f')):
            with self.assertRaises(ValueError):
                pcm.legacy(x)

    def test_options(self):
        self.assertEqual(frame_at(.5, 44101), 22051)
        self.assertEqual(options_to_parameters(['--room', '50', '--plate', '25']), dict(room=.5, plate=.25))
        for args in (['--room'], ['--foo', '50'], ['--plate', '0', '--plate', '50']):
            with self.assertRaises(ValueError):
                options_to_parameters(args)


class JournalTests(unittest.TestCase):
    def test_exclusive_and_verified(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            trial = provenance.Trial('control.01', Path(__file__), {}, root=root)
            with self.assertRaises(FileExistsError):
                provenance.Trial('control.01', Path(__file__), {}, root=root)
            self.assertEqual(list(provenance.catalog(root))[0]['status'], 'unfinished')
            out = trial.folder/'result.json'
            provenance.write_new(out, dict(metric=.015))
            trial.close(result=out)
            self.assertEqual(provenance.verify(trial.folder)['status'], 'measured')
            provenance.decide('control.01', 'hold', 'needs fresh recordings', root=root)
            with self.assertRaises(FileExistsError):
                provenance.decide('control.01', 'accept', 'cannot overwrite a decision', root=root)
            self.assertEqual(list(provenance.catalog(root))[0]['decision'], 'hold')
            out.write_text('{}')
            with self.assertRaises(ValueError):
                provenance.verify(trial.folder)

    def test_failed_trial(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            trial = provenance.Trial('control-failed', Path(__file__), {}, root=root)
            trial.close(error=ValueError('No source'))
            with self.assertRaises(ValueError):
                provenance.decide('control-failed', 'accept', 'invalid', root=root)
            self.assertEqual(list(provenance.catalog(root))[0]['status'], 'failed')
            for name in ('../x', 'bad/name', '', '.', 'x:stream'):
                with self.assertRaises(ValueError):
                    provenance.location(name, root)


@unittest.skipUnless(os.getenv('ATELIER_LIBRARY'), 'Set ATELIER_LIBRARY to the shared engine')
class LoadedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = Library(os.environ['ATELIER_LIBRARY'])

    def test_buffers_and_ownership(self):
        with Engine(self.lib) as e:
            for bad in (np.empty((10, 1), 'f'), np.empty((10, 2)), np.empty((10, 4), 'f')[:, ::2]):
                with self.assertRaises(ValueError):
                    e.process_into(bad)
            a = np.zeros((101, 2), 'f')
            a.flags.writeable = False
            with self.assertRaises(ValueError):
                e.process_into(a)
            with ThreadPoolExecutor(1) as pool:
                with self.assertRaises(RuntimeError):
                    pool.submit(e.state).result()
            with self.assertRaises(ValueError):
                e.set_parameters(gain=.6, room=3)
            self.assertEqual(e.parameters()['gain'], 1)
            for bad in (Event.on(0, -1, 120), Event.on(0, 21, 12.1), Event.on(22, 22, 44),
                        Event.parameter(1, 'gain', float('nan'))):
                with self.assertRaises(ValueError):
                    e.render(20, [Event.on(1, 60, 77), bad])
            self.assertEqual(e.state()['events'], 0)
            with self.assertRaises(ValueError):
                e.tone(21, 0)
            e.set_sample_rate(88200)
            self.assertEqual(e.tone(60, 36, .15).shape, (math.ceil(88200*.15), 2))
        e.close()
        with self.assertRaises(RuntimeError):
            e.state()

    def test_scheduled_partition(self):
        with Engine(self.lib, backend='sse2') as e:
            events = [Event.cc(1, 64, 127), Event.on(1, 61, 82), Event.on(48, 21, 127),
                      Event.off(128, 61), Event.parameter(567, 'gain', .8), Event.cc(932, 64, 0)]
            a = e.render(4800, events)
            e.set_parameters(gain=1)
            e.reset()
            b = schedule(e, 4800, events, chunk=19)
            np.testing.assert_array_equal(a, b)
            self.assertGreater(float(np.max(np.abs(a))), 1.e-5)
            with self.assertRaises(ValueError):
                schedule(e, 16, [Event.off(3, 21), Event.off(2, 21)])

    @unittest.skipUnless(os.getenv('ATELIER_CLI'), 'Set ATELIER_CLI for end-to-end checks')
    def test_product_writer(self):
        cli = Path(os.environ['ATELIER_CLI']).resolve(strict=True)
        (ROOT/'artifacts').mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=ROOT/'artifacts') as d:
            for i, args in enumerate(([], ['--room', '0', '--dynamics', '63', '--plate', '42'])):
                renderer = Batch(self.lib.path, args)
                for key, velocity, duration in [(21, 102, .1), (69, 1, .75), (108, 127, 3.7)]:
                    p = Path(d)/f'{i}-{key}.wav'
                    subprocess.run([cli, 'tone', str(key), str(velocity), str(duration), p, *args],
                                   check=True, stdout=subprocess.DEVNULL)
                    self.assertEqual(renderer.tone(key, velocity, duration)[0], provenance.digest(p))
                p = Path(d)/f'{i}.piano'
                p.write_text('piano 1\ntempo 0 60\npedal 0 127\nn 0.1 43 0.7 57\n'
                             'n 0.5 67 0.3 99\npedal 1.4 0\nend 2\n', encoding='ascii')
                subprocess.run([cli, 'render', p, p.with_suffix('.wav'), *args], check=True, stdout=subprocess.DEVNULL)
                events = [Event.cc(0, 64, 127), Event.on(4800, 43, 57), Event.on(24000, 67, 99),
                          Event.off(38400, 43), Event.off(38400, 67), Event.cc(67200, 64, 0)]
                self.assertEqual(renderer.performance(2, events)[0], provenance.digest(p.with_suffix('.wav')))


if __name__ == '__main__':
    unittest.main()
