"""R81b: single-note versus entire-train timing control, no reference data."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .measure import CENTERS, DLL, RATE, causal, digest, native, require

BINS = (1324, 2662)
N = RATE//50


def response(engine, shift, all_notes):
    events = []
    for i in range(11):
        start = i*5500 + (shift if i == 6 or all_notes else 0)
        events += [native.Event.on(start, 88, 100), native.Event.off(start+3900, 88)]
    on, audio, without = causal(engine, events)
    index = on[-6:, None]+np.arange(N+1)
    delta = audio[index]-without[index]
    require(np.isfinite(delta).all(), 'Invalid intervention')
    return delta, sha256(audio.tobytes()).hexdigest()


def components(x):
    # Stack the measurements with strike as first dimension, feature as second.
    low = np.fft.rfft(x[:, :N]*np.hanning(N)[None, :, None], axis=1)[:, 3:19]
    partials = []
    j = np.arange(-288, 289)
    taper = np.hanning(len(j))*np.exp(-2j*np.pi*np.outer(BINS, j)/RATE)
    for ms in CENTERS:
        partials.append(taper @ x[:, ms*48+j])
    return x[:, :N], low, *partials


def norms(x):
    full, low, p, q = components(x)
    def magnitude(z):
        return np.linalg.norm(z, axis=-1)
    return np.column_stack((magnitude(full.reshape(6, -1)), magnitude(low.reshape(6, -1)),
                            magnitude(p), magnitude(q)))


def trial(engine):
    fixed, base_hash = response(engine, 0, False)
    baseline = norms(fixed)
    rows, table = [], []
    for whole in (False, True):
        for delay in (18, 36):
            other, fingerprint = response(engine, delay, whole)
            if not whole:
                require(np.array_equal(other[0], fixed[0]), 'Changed earlier blow')
            ratios = norms(other-fixed)/baseline
            level = 20*np.log10(norms(other)/baseline)
            rows.append(dict(whole=whole, delay=delay, sha256=fingerprint,
                             ratio=ratios.round(8).tolist(), db=level.round(6).tolist()))
            table.append(ratios)
    half, full, a, b = table
    signal = half[1]
    effect = (signal >= .1) & (signal >= 3*full[1]) & (signal >= 8*np.maximum(a[1], b[1]))
    recover = (half[-1] < signal/4) & effect
    def both_centers(values):
        return (values[2:4] & values[4:6]).tolist()
    return [dict(fixed=base_hash, sensitive=both_centers(effect), recovered=both_centers(recover)), *rows]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dll', type=Path)
    dll = parser.parse_args().dll
    require(digest(dll) == DLL, 'Not the checked J binary')
    with native.Engine(dll, RATE, 'avx2') as engine:
        for record in trial(engine):
            print(json.dumps(record, separators=(',', ':'), allow_nan=False))
