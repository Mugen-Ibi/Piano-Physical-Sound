"""R152. Compare release behaviour with a separate reference build."""

import argparse
import csv
import ctypes as ct
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from research.framework.native import Engine, Event, Library
from research.framework.render import schedule

# Load only the local research build indicated by the caller.
api = ct.CDLL(str(Path(os.environ["ATELIER_RETURN_PROBE"]).resolve(strict=True))).run
i, f, v = ct.c_int, ct.c_float, ct.c_void_p
api.argtypes = [i, i, i, i, f, f, i, i, v, v, v]
api.restype = i


def run(
    events,
    frames,
    block=257,
    k=60,
    rate=48000,
    wide=1,
    room=1.0,
    resonance=1.0,
    snap=False,
):
    data = np.ascontiguousarray(events, dtype=np.int32).reshape(-1, 4)
    audio = np.empty((frames, 2), np.float32)
    if snap:
        track = np.empty(
            (frames + block - 1) // block + len(data) + 1,
            dtype=[
                ("f", "i4"),
                ("down", "i4"),
                ("latched", "i4"),
                ("rv", "i4"),
                ("lift", "f4"),
                ("motion", "f4"),
                ("sym", "f4"),
                ("rail", "f4"),
            ],
        )
    n = api(
        rate,
        wide,
        block,
        k,
        room,
        resonance,
        len(data),
        frames,
        data.ctypes.data,
        audio.ctypes.data,
        track.ctypes.data if snap else None,
    )
    if n < 0 or not np.isfinite(audio).all() or np.max(abs(audio)) > 1.0001:
        raise RuntimeError((n, k, rate, events[:4]))
    return (audio, track[:n]) if snap else audio


def db(x):
    return float(10 * np.log10(max(1e-30, np.mean(np.asarray(x, dtype=float) ** 2))))


def chord(rate=48000):
    e = []
    for i in range(5):
        t = round(rate * 0.36 * i)
        e.extend([(t, 3, 64, (0, 60, 127, 0, 0)[i]), (t, 3, 67, i * 26)])
        for j, k in enumerate([21, 35, 50, 61, 72, 81, 88, 89, 101, 108]):
            n = t + (j * 13 if i in (0, 3) else 0)
            v = (i * 57 + j * 19) % 127 + 1
            e.extend(
                [
                    (n, 1, k, v),
                    (n + int(rate * 0.19), 2, k, 0),
                    (n + int(rate * 0.21), 1, k, 85),
                    (n + int(rate * 0.23), 2, k, 0),
                ]
            )
    e += [(int(rate * 0.08), 3, 66, 127), (int(rate * 0.255), 3, 66, 0)]
    return sorted(e, key=lambda x: x[0])


def compatibility(old):
    for rate in (44100, 48000, 96000):
        for wide in (0, 1):
            commands = chord(rate)
            with Engine(Library(old), rate, "avx2" if wide else "sse2") as e:
                e.reset()
                a = schedule(e, rate * 2, [Event(*z) for z in commands], chunk=257)
            for mode in (-1, 0, 64, 127):
                b = run(
                    [
                        (f, 4 if mode == -1 else t, k, max(0, mode))
                        if t == 2
                        else (f, t, k, x)
                        for f, t, k, x in commands
                    ],
                    rate * 2,
                    257,
                    rate=rate,
                    wide=wide,
                )
                if not np.array_equal(a, b):
                    print(
                        "diff",
                        rate,
                        wide,
                        mode,
                        np.count_nonzero(a != b),
                        np.max(abs(a - b)),
                    )
                    raise AssertionError("compatibility")
            print("reference match", rate, wide, len(commands), flush=True)


def direct(outfile):
    rows = []
    stop = 13440
    n = stop + 14400

    def down(x):
        e = x["f"][(x["f"] > stop) & (x["lift"] == 0)]
        return (e[0] - stop) / 48 if len(e) else None

    for k in range(21, 109):
        for v in (64, 32, 1):
            y, s = run([(0, 1, k, 80), (stop, 2, k, v)], n, 48, k, snap=True)
            if v == 64:
                ref = y
                ref_s = s
            assert np.array_equal(ref[:stop], y[:stop])

            close = down(s)
            dt = close - down(ref_s) if close is not None else None
            if k < 89:
                assert abs(dt - {1: 45, 32: 16.29, 64: 0}[v]) < 1.1, (k, v, dt)
            else:
                assert np.array_equal(s["lift"], ref_s["lift"]) and np.array_equal(
                    s["motion"], ref_s["motion"]
                )
            part = slice(stop + 30 * 48, stop + 85 * 48)
            rows.append(
                {
                    "k": k,
                    "v": v,
                    "close_ms": close,
                    "delta_ms": dt,
                    "tail_db": db(y[part]),
                    "delta_db": db(y[part]) - db(ref[part]),
                    "residual": db(y - ref),
                }
            )
    with open(outfile, "x", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)
    for v in (32, 1):
        d = [r["delta_db"] for r in rows if r["v"] == v and r["k"] < 89]
        print(
            v,
            "mean, median, min, max, confirmed/68",
            np.mean(d),
            np.median(d),
            min(d),
            max(d),
            sum(m > 0.25 for m in d),
        )


def boundary():
    k = 60
    stop = 14400
    prev = None
    for t in range(2156, 2166):
        e = [(0, 1, k, 90), (4500, 3, 66, 127), (stop, 2, k, 1), (stop + t, 3, 66, 0)]
        y, s = run(e, stop + 13000, 1, k, room=0, snap=True)
        zero = s["f"][(s["f"] > stop) & (s["lift"] == 0)][0]
        print(
            t,
            zero - stop,
            db(y - prev) if prev is not None else "-",
            db(y[zero : zero + 1440]),
            flush=True,
        )
        prev = y


if __name__ == "__main__":
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("reference", type=Path, help="path to the 0.12.0 C ABI library")
    args.add_argument("out", type=Path, help="new CSV")
    params = args.parse_args()
    boundary()
    compatibility(params.reference.resolve(strict=True))
    direct(params.out)
