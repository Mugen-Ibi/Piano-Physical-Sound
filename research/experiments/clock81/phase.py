"""R81b/c: single-note, entire-train, release and pedal controls, no reference data."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from .measure import CENTERS, DLL, RATE, ROOT, causal, digest, main, native, require
from .probe import features, spread

BINS = (1324, 2662)
N = RATE//50


def response(engine, shift, all_notes=False, *, pedal=False, gap_only=False):
    events = [native.Event.cc(0, 64, 127)] if pedal else []
    for i in range(11):
        start = i*5500 + (shift if (i == 6 or all_notes) and not gap_only else 0)
        gap_shift = (int(i == 6)-int(i == 5))*shift if gap_only else 0
        events += [native.Event.on(start, 88, 100), native.Event.off(start+3900+gap_shift, 88)]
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


def both_centers(values):
    return (values[2:4] & values[4:6]).tolist()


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
    return [dict(fixed=base_hash, sensitive=both_centers(effect), recovered=both_centers(recover)), *rows]


def support(engine):
    rows, base, ratios = [], [], []
    for pedal in (False, True):
        fixed, fingerprint = response(engine, 0, pedal=pedal)
        if not pedal:
            control = norms(response(engine, 18)[0]-fixed)/norms(fixed)
        levels = np.array([spread(features(p)) for p in components(fixed)[2:]])
        base.append(levels)
        rows.append(dict(pedal=pedal, fixed=fingerprint, spread=levels.round(6).tolist()))
        for delay in (18, 36):
            other, fingerprint = response(engine, delay, pedal=pedal, gap_only=not pedal)
            require(np.array_equal(other[0], fixed[0]), 'Changed earlier blow')
            r = norms(other-fixed)/norms(fixed)
            ratios.append(r)
            rows.append(dict(pedal=pedal, gap_only=not pedal, delay=delay,
                             sha256=fingerprint, ratio=r.round(8).tolist()))
    gap, _, half, full = ratios
    signal = (half[1] >= .1) & (half[1] >= 3*full[1])
    return [dict(small_gap=both_centers(gap[1] <= control[1]/4),
                 sensitive=both_centers(signal), recovered=both_centers(signal & (half[-1] < half[1]/4)),
                 increased=np.all(base[1]-base[0] >= .5, axis=0).tolist()), *rows]


def replay(root, dll, expected):
    """Check a fresh build against every R81 row, including the audio digests."""
    results = main(root, dll, expected=expected)
    with native.Engine(dll, RATE, 'avx2') as engine:
        phase = trial(engine)
    with native.Engine(dll, RATE, 'avx2') as engine:
        damper = support(engine)
    require(digest(dll) == expected, 'Binary changed')
    for name, rows in (('results', results), ('phase', phase), ('damper', damper)):
        source = ROOT / 'research/measurements/clock81' / (name + '.jsonl')
        reference = [json.loads(s) for s in source.read_text(encoding='utf8').splitlines()]
        if name == 'results':
            require(reference[0]['dll'] == DLL, 'Unknown original build')
            reference[0]['dll'] = expected
        encoded = json.dumps(rows, allow_nan=False,
                             default=lambda a: a.round(6).tolist() if a.dtype.kind == 'f' else a.tolist())
        require(json.loads(encoded) == reference, 'Reproduction mismatch: ' + name)
        print(name, len(reference), 'matched', expected)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dll', type=Path)
    parser.add_argument('--damper', action='store_true')
    parser.add_argument('--replay', nargs=2, metavar=('DEVELOPMENT_ROOT', 'BUILD_SHA256'))
    args = parser.parse_args()
    dll = args.dll
    if args.replay:
        if args.damper:
            parser.error('Replay covers all three studies, including the damper control')
        replay(Path(args.replay[0]), dll, args.replay[1].lower())
        raise SystemExit
    require(digest(dll) == DLL, 'Not the checked J binary')
    with native.Engine(dll, RATE, 'avx2') as engine:
        for record in support(engine) if args.damper else trial(engine):
            print(json.dumps(record, separators=(',', ':'), allow_nan=False))
