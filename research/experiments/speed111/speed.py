"""R111. Within-key dynamics on the R107 development set, no new synthesis."""
import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from research.experiments.route107 import initial, simulate


B1 = tuple(range(12, 112, 11))
TIMES = ("H1", "early", "late", "wide")
METRICS = ("A0", "A8", "A3", "H", "A0-H", "A8-H", "A3-H")
SOURCES = ("rec", "J", "without8", "N8")
TESTS = [("weak", B1[2:5], B1[-2:]), ("mid", B1[5:8], B1[-2:]),
         ("pp", B1[:2], B1[-2:]), ("all", B1[:8], B1[-2:])]
TESTS += [(f"{v}-{u}", (v,), (u,)) for v, u in zip(B1, B1[1:])]


def data(folder, root):
    simulate.sources(root)
    rows = list(simulate.recordings())
    # Fail closed before opening audio if a collection or the velocity mapping changes.
    allowed = {("BiVib", k, v) for k in range(89, 109) for v in B1}
    allowed.update(("Plath", k, 102) for k in range(89, 109) if k % 3 != 1)
    allowed.update(("Iowa", k, v) for k in (93, 96, 105, 108) for v in (32, 116))
    allowed.update(("Iowa", k, 76) for k in (93, 96))
    if len(rows) != len(allowed) or {x[:3] for x in rows} != allowed:
        raise ValueError("R107 recordings changed")
    pairs = sorted((k, v) for _, k, v in allowed)
    captures = {}
    for mask in (0, 64, 72):
        with np.load(folder / f"{mask}.npz", allow_pickle=False) as cap:
            if not np.array_equal(cap["pairs"], pairs):
                raise ValueError("R107 capture mismatch")
            if not mask:
                sha, backend = cap["sha"], cap["backend"]
            if cap["sha"] != sha or cap["backend"] != backend:
                raise ValueError("different probe")
            captures[mask] = cap["tones"]
    if not np.array_equal(captures[0], captures[64]) or np.max(abs(captures[72])) >= .68:
        raise ValueError("limiting affects isolated notes")
    print("probe", sha, backend, "match", len(rows))
    return rows, {pair: (captures[0][i], captures[72][i]) for i, pair in enumerate(pairs)}


def features(levels):
    a = levels[:, [0, 1, 5], 1]
    h = levels[:, 3:4, 0]
    return np.column_stack((a, h, a-h))


def fixed_clocks(x, f, on, peak):
    rate = simulate.RATE
    y = initial.filter_tone(np.pad(x, ((round(.01*rate), 0), (0, 0))), rate)
    d = round(.002 * rate)
    return np.stack([initial.levels(y, rate, f, t) for t in (on, on-d, on+d, peak)])


def measure(rows, captures, path):
    out = defaultdict(dict)
    with path.open("w", encoding="utf-8", newline="\n") as stream:
        print("set,key,v,clock,source", *METRICS, sep=",", file=stream)
        for name, k, v, file, expected in rows:
            if name == "Plath":
                continue
            if expected and simulate.field.sha(file) != expected:
                raise ValueError("unexpected source")
            rate, audio = simulate.field.read(file)
            f = 440*2**((k-69)/12)
            target, _ = initial.clocks(audio, rate, f)
            j, without = captures[k, v]
            model, onset = initial.clocks(j, simulate.RATE, f)
            y = initial.filter_tone(np.pad(j, ((480, 0), (0, 0))), simulate.RATE)
            check, peak = initial.align(y, simulate.RATE, f)
            assert check == onset and simulate.RATE == 48000
            # Both diagnostics share J's exact clock, including the wide trigger.
            a = fixed_clocks(without, f, onset, peak)
            b = fixed_clocks(j.astype(float)-without, f, onset, peak)
            stack = np.stack([features(z) for z in (target, model, a, b)], axis=1)
            if not np.isfinite(stack).all():
                raise ValueError("nonfinite levels")
            out[name, k][v] = stack
            for t, clock in enumerate(TIMES):
                for i, source in enumerate(SOURCES):
                    values = [f"{x:.9f}" for x in stack[t, i]]
                    if source == "N8":
                        values[3:] = [""]*4  # The short readout has no late H reference.
                    print(name, k, v, clock, source, *values, sep=",", file=stream)
    return out


def contrast(bank, keys, lo, hi):
    def average(k, velocities):
        return np.mean([bank[k][v] for v in velocities], axis=0)

    d = np.stack([average(k, hi)-average(k, lo) for k in keys])
    np.testing.assert_allclose(d[..., 4:], d[..., :3]-d[..., 3:4], atol=1e-10)
    return d


def report(takes):
    print("set,keys,from,clock,metric,n,rec_mean,J_mean,error_mean,error_median,"
          "positive,min,max,without8_mean,N8_mean")
    detail = []
    for name in ("BiVib", "Iowa"):
        bank = {k: samples for (source, k), samples in takes.items() if source == name}
        for first, last in ((89, 99), (100, 108)):
            keys = sorted(k for k in bank if first <= k <= last)
            groups = TESTS if name == "BiVib" else [("extremes", (32,), (116,))]
            for label, lo, hi in groups:
                d = contrast(bank, keys, lo, hi)
                for t, clock in enumerate(TIMES):
                    for i, metric in enumerate(METRICS):
                        rec, j, without, n8 = d[:, t, :, i].T
                        error = j-rec
                        # N8's late H is not a suitable reference for a ratio.
                        print(name, f"{first}-{last}", label, clock, metric, len(keys),
                              *(f"{v:.6f}" for v in (rec.mean(), j.mean(), error.mean(),
                                                      np.median(error))), sum(error > 0),
                              f"{error.min():.6f}", f"{error.max():.6f}", f"{without.mean():.6f}",
                              f"{n8.mean():.6f}" if i < 3 else "-", sep=",")
                        if label in ("weak", "mid", "extremes"):
                            detail.extend((name, k, label, clock, metric, x, y, y-x)
                                          for k, x, y in zip(keys, rec, j))
    print("set,key,from,clock,metric,rec,J,error")
    for *labels, x, y, z in detail:
        print(*labels, f"{x:.6f}", f"{y:.6f}", f"{z:.6f}", sep=",")
    print("set,keys,v,clock,metric,n,rec,J,error_mean,error_median,positive")
    for first, last in ((89, 99), (100, 108)):
        for v in B1:
            x = np.stack([takes["BiVib", k][v][0] for k in range(first, last+1)])
            for i in range(4, 7):
                rec, j = x[:, :2, i].T
                err = j-rec
                print("BiVib", f"{first}-{last}", v, "H1", METRICS[i], len(x),
                      *(f"{a:.6f}" for a in (rec.mean(), j.mean(), err.mean(), np.median(err))),
                      sum(err > 0), sep=",")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("captures", type=Path)
    parser.add_argument("levels", type=Path)
    parser.add_argument("--root", type=Path, default=simulate.ROOT)
    args = parser.parse_args()
    rows, bank = data(args.captures, args.root)
    report(measure(rows, bank, args.levels))


if __name__ == "__main__":
    main()
