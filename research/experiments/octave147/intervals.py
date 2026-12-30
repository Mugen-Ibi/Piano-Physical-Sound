"""Recompute R147, R149 and R151 interval summaries using only model CSVs."""
import argparse
from pathlib import Path
from statistics import fmean

import pairs


def fit(original, trial):
    def weight(key):
        z = max(0, min(1, (key-81)/12))
        return z*z*(3-2*z)

    numerator = denominator = 0.
    for gap, n, m in pairs.PAIRS:
        if (n, m) not in {(2, 1), (4, 2), (3, 1), (4, 1)}:
            continue
        keys = sorted(key for key in original.keys() & trial.keys()
                      if key[:3] == ('model', f'{n}:{m}', 0) and 69 <= key[3] <= 81)
        for key in keys:
            k = key[3]
            g = weight(k+gap) - weight(k)
            w = (2 if (n, m) == (2, 1) else 1) / len(keys)
            numerator += w * g * (original[key]['cents'] - trial[key]['cents'])
            denominator += w * g*g
    return numerator/denominator


def report(tables, fields, low, high):
    common = set.intersection(*(set(t) for t in tables))
    print('lower_keys,win,pair,keys,' + ','.join(name for name, _, _ in fields))
    for win in (0, 1):
        for _, n, m in pairs.PAIRS:
            pair = f'{n}:{m}'
            keys = sorted(k for k in common if k[:3] == ('model', pair, win)
                          and low <= k[3] <= high)
            if not keys:
                continue
            # Each key already contains the median signed difference over
            # usable velocities. Take absolute values before averaging keys.
            values = [fmean(abs(tables[i][k][stat]) for k in keys)
                      for _, i, stat in fields]
            print(f'{low}-{high}', win, pair, len(keys),
                  *(f'{v:.6f}' for v in values), sep=',')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folders', nargs=3, type=Path, help='J, Q, T in that order')
    parser.add_argument('--mode', choices=('centroid', 'peak'), default='centroid')
    args = parser.parse_args()
    tables = [pairs.consolidate(pairs.measure(d / 'model.csv', args.mode, last=81))
              for d in args.folders]
    print('one_parameter_fit_cents', fit(*tables[:2]), sep=',')
    report(tables[:1], [('J_Hz', 0, 'hz'), ('shift_Hz', 0, 'offset_hz')], 45, 60)
    report(tables, [(f'{m}_Hz', i, 'hz') for i, m in enumerate('JQT')], 69, 81)


if __name__ == '__main__':
    main()
