"""Development only. Compare stereo partial trajectories against J."""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import wavfile
from research.experiments.voicing07.collect import field, sources
from research.framework.native import Engine


def trajectory(k, rate, signal):
    x = field.align(rate, signal)[0]
    n = round(.08 * rate)
    idx = np.rint(np.arange(.04, 1.421, .02) * rate).astype(int)
    y = np.stack([x[i:i+n] for i in idx])
    p = (abs(np.fft.rfft(y * np.hanning(n)[None, :, None], axis=1))**2).sum(axis=-1)
    freq = np.fft.rfftfreq(n, 1/rate)
    f0 = 440 * 2**((k-69)/12.)
    h = np.stack([p[:, abs(freq-i*f0) < .38*f0].sum(1) for i in range(1, 9)], 1)
    db = field.db(h/h[0].sum())
    delta = db - db[:1]
    level = field.db(np.mean(y*y, axis=(1, 2)))
    samples = x[round(.04*rate):round(.36*rate)]
    z = abs(np.fft.rfft(samples * np.hanning(len(samples))[:, None], n=4*rate, axis=0))**2
    lo, hi = round(.95*f0*4), round(1.05*f0*4)
    peak = lo + np.argmax(z[lo:hi].sum(axis=-1))
    return dict(low=delta[1:, :3], balance=delta[1:, 1:]-delta[1:, :1], initial=db[0],
                rise=(db-np.minimum.accumulate(db, axis=0)).max(axis=0)[:3],
                tail=level[-1]-level[0], pitch_cents=1200*np.log2(peak/4/f0))


def measure(args):
    sources(args.sources)
    rows, focus = [], {}
    with Engine(args.base) as j, Engine(args.trial) as m:
        for split in ('dev', 'b1'):
            for s, k, v, path, digest in field.entries(split):
                if not 45 <= k <= 71:
                    continue
                if digest and field.sha(path) != digest:
                    raise ValueError(path)
                ref = trajectory(k, *field.read(path, seconds=4))
                pair = [trajectory(k, 48000, e.tone(k, v, 2.6)) for e in (j, m)]
                errors = {key: [np.mean(abs(a[key]-target)) for a in pair] for key, target in ref.items()}
                rows.append((s, v, errors))
                if s == 'Plath' and k in (48, 60, 66):
                    focus[k] = dict(delta_at_800_ms=np.stack([a['low'][35] for a in [ref, *pair]]).round(4).tolist(),
                                    tail_db=np.round([a['tail'] for a in [ref, *pair]], 4).tolist(),
                                    peak_cent=np.round([a['pitch_cents'] for a in [ref, *pair]], 4).tolist())
                    for name, engine in [('J', j), ('M', m)]:
                        wavfile.write(args.out/name/f'{k}.wav', 48000, engine.tone(k, v, 2.6))
    result = dict(sha=[field.sha(p) for p in (args.base, args.trial)], focus=focus, groups={})
    for source in ('Plath', 'Iowa', 'BiVib'):
        for label, lo, hi in [('forte', 91, 127), ('medium', 46, 90), ('soft', 1, 45)]:
            sets = [r for s, v, r in rows if s == source and lo <= v <= hi]
            if sets:
                result['groups'][source+'-'+label] = dict(
                    n=len(sets), **{key: np.mean([a[key] for a in sets], axis=0).round(5).tolist()
                                    for key in sets[0]})
    print(json.dumps(result, allow_nan=False, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('base', type=Path)
    parser.add_argument('trial', type=Path)
    parser.add_argument('--sources', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    measure(parser.parse_args())
