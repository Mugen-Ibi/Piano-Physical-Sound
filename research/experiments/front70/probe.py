"""Post-hoc projection checks. No samples leave the native instruments."""
import json
from pathlib import Path

import numpy as np

from research.experiments.voicing07.collect import field
from research.framework.native import Engine
from .measure import summarize


def probes(engine):
    # Fix the onset to the full rendering. Compare mid/side quadrature over
    # individual partial bands and the relative power of the plate increment.
    rows = []
    for k in range(46, 73):
        engine.set_parameters(room=1, plate=1)
        full = engine.tone(k, 102, .32).astype(float)
        pos = int(np.argmax(abs(full).max(axis=1) >= .12*abs(full).max()))
        engine.set_parameters(room=0)
        dry = engine.tone(k, 102, .32).astype(float)
        engine.set_parameters(plate=0)
        base = engine.tone(k, 102, .32).astype(float)
        if max(abs(x).max() for x in (full, dry, base)) >= .68:
            raise ValueError('Limiter may bias subtraction')

        def transform(x):
            block = x[pos+960:pos+5760]
            l, r = np.fft.rfft(block.T*np.hanning(len(block)))
            return np.array([l+r, l-r])

        paths = [transform(x) for x in (base, dry, full, dry-base)]
        freq = np.fft.rfftfreq(4800, 1/48000)
        fundamental = 440 * 2**((k-69)/12)
        for n in range(1, 9):
            band = abs(freq-fundamental*n) < .38*fundamental
            scores = []
            for waves in paths[:3]:
                m, s = waves[:, band]
                scores.append(abs(np.imag(np.vdot(m, s))) / (np.linalg.norm(m)*np.linalg.norm(s)))
            ratio = field.db(np.sum(abs(paths[3][:, band])**2) / np.sum(abs(paths[0][:, band])**2))
            rows.append([n, *scores, ratio])
    rows = np.array(rows)
    return {k: np.median(v[:, 1:], axis=0).round(5).tolist() for k, v in
            [('first', rows[rows[:, 0] == 1]), ('higher', rows[rows[:, 0] > 1])]}


def inspect(version):
    with Engine(f'artifacts/{version}/v.dll') as e:
        balance = []
        for key in (74, 75):
            x = e.tone(key, 76, .2)[960:].astype(float)
            l, r = np.mean(x*x, axis=0)
            balance.append(round(float(field.db(r/l)), 5))
        return dict(balance_74_75=balance, quadrature_and_plate=probes(e))


if __name__ == '__main__':
    result = {tag: inspect(tag) for tag in 'JFG'}
    rows = json.loads(Path('artifacts/G/details.json').read_bytes())
    for v, duplicate in ((100, 58), (67, 46)):
        clean = [r for r in rows if r['velocity'] == v and 46 <= r['key'] <= 72 and r['key'] != duplicate]
        result[str(v)] = summarize(clean)
    print(json.dumps(result, allow_nan=False))
