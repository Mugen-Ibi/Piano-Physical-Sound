"""R159. Four case resonances at every sample of a retreating rail."""

import argparse
import csv
import ctypes as ct
from pathlib import Path

import numpy as np
from probe import db, run


def worst_at(row):
    rate, k, v, cc, t = (row[z] for z in ("rate", "k", "rv", "cc", "at"))
    off = rate // 5

    def one(n):
        seq = [(0, 1, k, 80), (0, 3, 64, cc), (off, 2, k, v), (off + n, 3, 64, 0)]
        return run(seq, rate // 2, rate=rate, k=k)[off:]

    return db(one(t) - one(t + 1))


def test(handle, rate, k, lift, cc):
    x = np.empty((rate // 12, 9), np.float64)
    n = handle(rate, k, lift, cc, x.ctypes.data, len(x))
    assert n > 0
    x = x[:n]
    err = np.diff(x, axis=0)
    difference = np.linalg.norm(err[:, 1:].reshape(-1, 4, 2), axis=2).max(axis=1)
    j = int(np.argmax(difference))
    return {
        "rate": rate,
        "k": k,
        "rv": lift,
        "cc": cc,
        "n": n,
        "max_energy": float(x[:, 0].max()),
        "max_delta_energy": float(abs(err[:, 0]).max()),
        "max_modal_step": float(difference[j]),
        "at": j,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rail", type=Path, help="local research rail library")
    parser.add_argument("out", type=Path, help="new CSV")
    opt = parser.parse_args()
    handle = ct.CDLL(str(opt.rail.resolve(strict=True))).rail
    i = ct.c_int
    handle.argtypes = [i, i, i, i, ct.c_void_p, i]
    handle.restype = i
    args = [
        (48000, k, v, d)
        for k in (60, 29, 80)
        for v in (1, 32, 55, 62, 63, 64)
        for d in (64, 96, 48, 90)
    ]
    args += [
        (r, 60, v, d) for r in (44100, 96000) for v in (1, 32, 64) for d in (64, 96)
    ]
    with open(opt.out, "x", newline="") as fp:
        for no, a in enumerate(args):
            row = test(handle, *a)
            row["output_delta_dbfs"] = worst_at(row)
            if not no:
                w = csv.DictWriter(fp, fieldnames=row)
                w.writeheader()
            w.writerow(row)
            fp.flush()
            if no % 12 == 0:
                print(no, row, flush=True)
