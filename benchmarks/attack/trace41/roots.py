"""Localized binary64 check on the force-difference leader of each backend."""
from __future__ import annotations

import argparse
import numpy as np

from .study import FIELDS, LEVELS, WIDTHS, c, first, position, ranking, read, require


def reference(rows):
    active = rows[:, 3] > 0
    free, comp, compliance, dt, k, p, h = rows[active, :7].astype(np.float64).T
    require((compliance > 0).all() and (k > 0).all() and (p > 1).all() and (h >= 0).all(),
            "monotonic contact")
    mid = .5 * (free + comp)
    lo = np.zeros(len(mid))
    hi = np.where(mid > 0, 950., 0.)

    def target(f):
        mm = 1000 * np.maximum(mid - .5 * compliance * f, 0.)
        damp = np.clip(1 + h * (free - comp - compliance * f) / dt,
                       float(np.float32(.18)), float(np.float32(1.9)))
        return np.minimum(950., k * mm ** p * damp)

    for _ in range(54):
        trial = (lo + hi) / 2
        left = target(trial) > trial
        lo[left] = trial[left]
        hi[~left] = trial[~left]
    require((hi - lo <= 2.e-12).all() and (target(lo) >= lo).all() and (target(hi) <= hi).all(),
            "lost bracket")
    result = np.zeros(len(rows))
    result[active] = (lo + hi) / 2
    return result


def peak(z):
    i = int(np.abs(z).argmax())
    return dict(index=position(i), magnitude=abs(float(z[i])))


def study(x, y):
    key = int(ranking(x, y).argmax())
    x = x[:, key]
    y = y[:, key]
    w = reference(x)
    l = reference(y)
    a = x[:, 7].astype(float)
    b = y[:, 7].astype(float)
    diff = np.abs(a - b)
    events = {"peak": int(diff.argmax()), **{f"over_{z}": first(diff > z) for z in LEVELS}}
    both = (x[:, 3] > 0) & (y[:, 3] > 0)
    same = (x[:, :7].view("<u4") == y[:, :7].view("<u4")).all(axis=1)
    events["same_inputs_force"] = first(both & same & (diff > 0))
    events["different_active"] = first((x[:, 3] > 0) != (y[:, 3] > 0))
    events["different_positive"] = first((a > 0) != (b > 0))
    events["first_input"] = first(both & ~same)
    events["first_output"] = first((x[:, 10:13] != y[:, 10:13]).any(axis=1))
    sites = sorted({t for i in events.values() if i is not None
                    for t in (i - 1, i, i + 1) if 0 <= t < len(a)})
    return dict(midi=key + 21, identical_input_different_force=int((both & same & (diff > 0)).sum()),
                computed=[int((z[:, 3] > 0).sum()) for z in (x, y)],
                root_diff=peak(w - l), win_local=peak(a - w), linux_local=peak(b - l),
                local_delta=peak((a - w) - (b - l)), force_peak=peak(a - b),
                events={k: position(i) for k, i in events.items()},
                samples=[dict(index=position(t), win=x[t, :13].tolist(), linux=y[t, :13].tolist(),
                              ref=[float(w[t]), float(l[t])]) for t in sites])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("name")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    root = c.ledger.location(args.name, c.ROOT)
    traces = read(root)
    result = dict(code=c.sha(__file__), plan=c.sha(c.HERE / "roots-plan.md"),
                  analysis=c.sha(c.HERE / "study.py"), fields=FIELDS,
                  controls={osname: c.sha(root / osname / "control/done.json") for osname in c.PRIOR})
    for width, x, y in zip(WIDTHS, *traces.values()):
        result[width] = study(x, y)
    f = root / "roots-v2.json"
    if not args.verify:
        c.write(f, result)
    require(result == c.load(f), "root study")
    print(c.sha(f))


if __name__ == "__main__":
    main()
