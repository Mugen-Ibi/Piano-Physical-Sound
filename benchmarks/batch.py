"""A07 controlled comparison of the product CLI and the in-process research API.

Compare legacy PCM identities and decoded arrays, including the WAV header.
The CLI uses durable CREATE_NEW / FlushFileBuffers writes. The memory profile
includes all compatible format conversions and a SHA-256 digest. Both return
the same data for analysis. One worker, alternating paired order.
"""
import argparse
import ctypes
import hashlib
import json
from pathlib import Path
import platform
import random
import statistics as stats
import subprocess
import sys
import tempfile
import time

import numpy as np
from scipy.io import wavfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.framework.render import Batch
from research.framework import pcm

NOTES = ((21, 50), (28, 127), (36, 64), (43, 30), (48, 96), (56, 54),
         (60, 76), (69, 88), (78, 103), (88, 5), (96, 86), (108, 113))
DURATIONS = (.08, .5, 3.)
SEED = 71023


def pin_worker(index):
    """CLI children inherit this worker process's CPU mask on Windows."""
    if sys.platform != 'win32' or not 0 <= index < 64:
        raise ValueError('Expected a logical CPU in the current Windows group')
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    current = kernel.GetCurrentProcess
    current.restype = ctypes.c_void_p
    mask = kernel.SetProcessAffinityMask
    mask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
    if not mask(current(), 1 << index):
        raise ctypes.WinError(ctypes.get_last_error())


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def breakdown(library):
    """Descriptive, separate run. A fresh worker, four repetitions of 12 keys."""
    batch = Batch(library)
    model = batch.instance()
    rng = random.Random(23)
    notes = list(NOTES)
    stats_by_length = {}
    clock = time.perf_counter
    for seconds in DURATIONS:
        batch.tone(60, 66, seconds)
        timings = []
        for _ in range(4):
            rng.shuffle(notes)
            for key, velocity in notes:
                start = clock()
                raw = model.tone(key, velocity, seconds)
                a = clock()
                q = pcm.quantize(raw)
                b = clock()
                checksum = pcm.digest(q)
                c = clock()
                decoded = q.astype(np.float64) / 8388608
                d = clock()
                if not checksum or not len(decoded):
                    raise ValueError('Missing samples')
                timings.append([a-start, b-a, c-b, d-c])
        stats_by_length[str(seconds)] = dict(n=len(timings),
            mean_ms=(np.mean(timings, axis=0)*1000).tolist(),
            median_ms=(np.median(timings, axis=0)*1000).tolist())
    return dict(order=['tone', 'quantize', 'digest', 'decode'], stats=stats_by_length)


def run(cli, library, scratch, rounds):
    rng = random.Random(SEED)
    start = time.perf_counter()
    batch = Batch(library)
    batch.instance()
    init = time.perf_counter() - start

    def cli_one(key, velocity, seconds):
        path = scratch/'probe.wav'
        subprocess.run([cli, 'tone', str(key), str(velocity), str(seconds), path],
                       check=True, stdout=subprocess.DEVNULL)
        rate, raw = wavfile.read(path)
        if rate != 48000 or raw.ndim != 2 or raw.shape[1] != 2 or raw.dtype != np.int32:
            raise ValueError('Unexpected product format')
        checksum = sha(path)
        path.unlink()  # Only this benchmark's freshly created, verified scratch file
        return checksum, raw.astype(np.float64) / 2147483648.

    def take(fn, notes, duration):
        t = time.perf_counter()
        data = [fn(k, v, duration) for k, v in notes]
        return time.perf_counter()-t, data

    observations = []
    hashes = {}
    for d in DURATIONS:
        first = cli_one(60, 76, d)
        other = batch.tone(60, 76, d)
        if first[0] != other[0] or not np.array_equal(first[1], other[1]):
            raise ValueError('Warm-up mismatch')
    for i in range(rounds):
        order = list(DURATIONS)
        rng.shuffle(order)
        for d in order:
            notes = list(NOTES)
            rng.shuffle(notes)
            reverse = (i + DURATIONS.index(d)) % 2
            if reverse:
                b, y = take(batch.tone, notes, d)
                a, x = take(cli_one, notes, d)
            else:
                a, x = take(cli_one, notes, d)
                b, y = take(batch.tone, notes, d)
            for kv, (before, p), (after, q) in zip(notes, x, y, strict=True):
                code = f'{d}-{kv[0]}-{kv[1]}'
                if before != after or hashes.setdefault(code, before) != before or not np.array_equal(p, q):
                    raise ValueError(f'PCM mismatch {code}')
            observations.append(dict(seconds=d, repeat=i, first='memory' if reverse else 'cli',
                                     cli=a, memory=b, ratio=a/b))
            print(i, d, f'{a:.4f} {b:.4f} {a/b:.2f}x', flush=True)
    summary = {}
    for d in DURATIONS:
        rows = [r for r in observations if r['seconds'] == d]
        ratio = [r['ratio'] for r in rows]
        summary[str(d)] = dict(cli_median_s=stats.median(r['cli'] for r in rows),
                               memory_median_s=stats.median(r['memory'] for r in rows),
                               median_ratio=stats.median(ratio), min_ratio=min(ratio), max_ratio=max(ratio))
    return dict(id='A07', variant='serial', seed=SEED, rounds=rounds, notes=NOTES,
                python=sys.version, system=platform.platform(), processor=platform.processor(),
                setup_seconds=init, cli_sha256=sha(cli), library_sha256=sha(library),
                active=batch.descriptor, identity=hashes, observations=observations, summary=summary)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('cli', type=Path)
    p.add_argument('library', type=Path)
    p.add_argument('out', type=Path)
    p.add_argument('--rounds', type=int, default=8)
    p.add_argument('--pin', type=int, help='Pin this benchmark worker to one Windows logical CPU')
    p.add_argument('--parts', action='store_true', help='Only measure the memory path by processing stage')
    a = p.parse_args()
    if a.rounds < 2 or a.rounds % 2:
        p.error('Use a positive even number of rounds')
    if a.out.exists() or not a.out.resolve().is_relative_to(ROOT):
        p.error('Choose a new output inside this project')
    a.out.parent.mkdir(exist_ok=True, parents=True)
    if a.pin is not None:
        pin_worker(a.pin)
    if a.parts:
        result = breakdown(a.library.resolve(strict=True))
    else:
        with tempfile.TemporaryDirectory(dir=a.out.parent) as work:
            result = run(a.cli.resolve(strict=True), a.library.resolve(strict=True), Path(work), a.rounds)
    result['cpu_pin'] = a.pin
    with a.out.open('x', encoding='utf8', newline='\n') as f:
        json.dump(result, f, indent=1, allow_nan=False)
        f.write('\n')
    print(result.get('summary', result.get('stats')))
