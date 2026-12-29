"""Attribute B1 treble errors to the individual time windows and ERB centres."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

import numpy as np

from .collect import ROOT, Batch, field, sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('libraries', type=Path, nargs='+')
    parser.add_argument('--sources', type=Path, default=ROOT)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=2)
    args = parser.parse_args()
    sources(args.sources)
    models = [Batch(path) for path in args.libraries]
    entries = [r for r in field.entries('b1') if r[1] >= 76]
    if len(entries) != 330:
        raise ValueError('Incomplete reference set')

    def fine(rate, signal):
        return np.maximum(-55., field.db(field.analyze(rate, signal)['fine'][:5]))

    def one(row):
        _, k, v, p, _ = row
        ref = fine(*field.read(p))
        errors = [fine(48000, model.tone(k, v)[1]) - ref for model in models]
        return np.stack(errors)

    with ThreadPoolExecutor(args.workers) as pool:
        # model, window, performance, ERB band
        data = np.stack(list(pool.map(one, entries))).transpose(1, 2, 0, 3)
    edges = np.log10(1 + .00437 * field.BANDS[[0, -1]])
    centres = (10 ** np.linspace(*edges, field.N_ERB) - 1) / .00437
    hz = np.broadcast_to(centres, data.shape[2:])
    f1 = 440 * np.exp2((np.array([e[1] for e in entries])[:, None]-69)/12)
    low = hz < 440
    first = abs(hz-f1) < .30 * f1
    high = (hz >= 3500) & ~first
    rest = ~(low | first | high)
    if not np.all(low.astype(int) + first + high + rest == 1):
        raise ValueError('Overlapping bands')
    result = dict(libraries=list(map(field.sha, args.libraries)), n=len(entries),
                  windows=field.WINDOWS[:5], all=abs(data).mean(axis=(2, 3)).round(6).tolist())
    for label, mask in [('sub440', low), ('near_F1', first), ('other_high', high), ('other_mid', rest)]:
        obs = data[:, :, mask]
        contribution = (abs(obs)-abs(obs[:1])).sum(axis=2) / hz.size
        result[label] = dict(bins=int(mask.sum()), contribution=contribution.round(6).tolist(),
                             bias=obs.mean(axis=2).round(6).tolist())
    with args.output.open('x', encoding='utf8') as out:
        json.dump(result, out, allow_nan=False, separators=(',', ':'))
        out.write('\n')


if __name__ == '__main__':
    main()
