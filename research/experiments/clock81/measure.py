"""R81. Run in memory on the seven previously opened treble MF repeats and a fixed key-88 test."""
import argparse
import json
import platform
from hashlib import sha256
from pathlib import Path

import numpy as np
import scipy

from research.experiments.strike48 import cohort as c
from research.framework import native, render
from research.framework.provenance import ROOT, digest
from .probe import analyze, arrivals, lines, require, selftest

RATE = 48000
DLL = '9702718a6680ec7cb7b9f0cb3e72baaf9476bbb2406240adfe380c27480ab01e'
CENTERS = (9, 14)


def panel(root):
    c.m.maps.ROOT = root/'build-rd-ref/maps'
    history = ROOT/'research/measurements/repeat62/results.jsonl'
    records = [json.loads(line) for line in history.read_text('utf8').splitlines()]
    path = root/'out/rd07/mapsdevr32/results.json'
    require(digest(path) == c.PINS['r32'] == records[0]['R48'], 'Development archive changed')
    data = c.read(path)
    rows = [r for r in data['rows'] if r['style'] == 'RE']
    require(data['split'] == 'dev' and len(rows) == len(records)-4 == 28, 'Expected R62 repeats')
    for r, prior in zip(rows, records[4:], strict=True):
        require(r['keys'] == [prior['key']]*15 and r['velocities'] == [prior['velocity']]*15
                and (r['pedal'], r['flags']) == (prior['pedal'], prior['flags']), 'R62 mismatch')
    subset = [r for r in rows if r['keys'][0] >= 76 and r['velocities'][0] >= 60]
    require(sorted(r['keys'][0] for r in subset) == [81, 84, 93, 96, 102, 105, 108], 'Wrong subset')
    return subset


def evidence(x, rate, on, key, omitted=None):
    hz = lines(x, rate, on[0], key)
    return dict(hz=hz, windows=[analyze(x, rate, on, hz, d, omitted) for d in CENTERS])


def onsets(events):
    return np.array([e.frame for e in events if e.kind == native.NOTE_ON])


def causal(engine, events):
    def play(n, seq):
        engine.reset()
        audio = render.schedule(engine, n, seq)
        require(np.isfinite(audio).all(), 'Nonfinite output')
        return audio

    on = onsets(events)
    x = play(events[-1].frame+RATE//10, events)
    omitted = np.full(x.shape, np.nan)
    for t in on[-6:]:
        stop = int(t)+round(.021*RATE)
        require(not any(t < e.frame < stop for e in events), 'Another event inside the window')
        without = play(stop, [e for e in events if e.frame < t])
        require(np.array_equal(x[:t], without[:t]), 'Mismatched causal prefixes')
        omitted[t:stop] = without[t:stop]
    return on, x, omitted


def synth(engine, events):
    key = next(e.number for e in events if e.kind == native.NOTE_ON)
    on, x, omitted = causal(engine, events)
    study = evidence(x.astype(float), RATE, on, key, omitted)
    study['sha256'] = sha256(x.tobytes()).hexdigest()
    return study, x


def transfer(events, lag):
    i = -1
    moved = []
    for e in events:
        if e.kind == native.NOTE_ON:
            i += 1
        shift = 0 if e.kind == native.CONTROL else int(lag[i])
        moved.append(native.Event(e.frame+shift, e.kind, e.number, e.value))
    require(i+1 == len(lag) and all(a.frame <= b.frame for a, b in zip(moved, moved[1:])), 'Overlap')
    return moved


def compare(engine, row):
    perf, wav, (_, events) = c.performance(row)
    rate, x = c.m.fs.read(wav, seconds=6)
    key, velocity = perf.notes[0][2:]
    midi = np.array([n[0] for n in perf.notes])
    offset = c.c.first_offset(c.c.highpass(rate, x), rate, midi[0], background_end=.32)
    grid = np.rint((midi+offset)*rate).astype(int)
    shifts, ears = arrivals(x, rate, grid)
    ref = evidence(x, rate, grid+shifts, key)
    lag = np.rint(shifts*RATE/rate).astype(int)
    j, audio = synth(engine, events)
    error = arrivals(audio.astype(float), RATE, onsets(events))[0]
    t, _ = synth(engine, transfer(events, lag))
    index = dict(key=key, velocity=velocity, pedal=perf.pressed, ears_ms=ears,
                 j_error_ms=max(abs(error[-6:]))*1000/RATE,
                 ioi_ms=np.sqrt(np.mean(np.diff(shifts[-6:])**2))*1000/rate,
                 lag_ms=shifts*1000/rate, ref=ref, J=j, T=t)
    return index, lag


def clock(engine, lag):
    fixed = np.zeros(11, dtype=int)
    dv = [0, 2, -2, -2, 2, 0, -2, 2, 2, -2, 0]
    result = {}
    for name, timing, velocity in [('fixed', fixed, fixed), ('time', lag, fixed),
                                   ('speed', fixed, dv), ('both', lag, dv)]:
        events = []
        for i, v in enumerate(velocity):
            start = i*5500
            events += [native.Event.on(start, 88, int(100+v)), native.Event.off(start+3900, 88)]
        result[name], _ = synth(engine, transfer(events, timing))
    return result


def summarize(rows):
    valid = [r for r in rows if max(r['ears_ms'], r['j_error_ms']) <= .25 and
             min(min(w['margin']) for k in ('ref', 'J', 'T') for w in r[k]['windows']) >= 10]
    result = dict(keys=[r['key'] for r in valid], scores=[])
    if not valid:
        return result
    result['ioi_ms'] = np.median([r['ioi_ms'] for r in valid])
    for i in range(len(CENTERS)):
        def matrix(source, field):
            return np.array([r[source]['windows'][i][field] for r in valid])

        def med(x):
            return np.median(x, axis=0)

        ref, j, t = (matrix(k, 'estimate') for k in ('ref', 'J', 'T'))
        err_j, err_t = (med(abs(matrix(k, 'exact')-matrix(k, 'estimate'))) for k in ('J', 'T'))
        gap, a, b = med(ref-j), med(abs(ref-j)), med(abs(ref-t))
        usable = (len(valid) >= 4) & (np.maximum(err_j, err_t) <= .25)
        result['scores'].append(dict(
            reference=med(ref), J=med(j), T=med(t), gap=gap, distance_J=a, distance_T=b,
            error_J=err_j, error_T=err_t, usable=usable, timing=usable & (gap >= .5) & (2*b <= a)))
    return result


def main(root, dll, *, expected=DLL):
    require(digest(dll) == expected, 'Unexpected engine binary')
    with native.Engine(dll, RATE, 'avx2') as engine:
        info = dict(dll=expected, rate=RATE, backend=engine.state()['backend'], controls=engine.parameters(),
                    r32=c.PINS['r32'], python=platform.python_version(), numpy=np.__version__,
                    scipy=scipy.__version__, oracle_db=selftest())
        rows = []
        for row in panel(root):
            data, lag = compare(engine, row)
            rows.append(data)
            if data['key'] == 84:
                shifts = lag[-11:]-lag[-11]
        grid = clock(engine, shifts)
    require(digest(dll) == expected, 'Binary changed')
    return [info, summarize(rows), *rows, dict(frames=shifts), *({name: w} for name, w in grid.items())]


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('dll', type=Path)
    args = parser.parse_args()
    for record in main(args.root, args.dll):
        print(json.dumps(record, default=lambda a: a.round(6).tolist() if a.dtype.kind == 'f' else a.tolist(),
                         separators=(',', ':'), allow_nan=False))
