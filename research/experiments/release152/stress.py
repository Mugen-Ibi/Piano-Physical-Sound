"""R152 edge cases: fast handovers, varying pedal support, high load."""

from time import perf_counter

import numpy as np
from probe import db, run


def dense(rate):
    seq = []
    # Every key at all 127 velocities, struck together in unphysical bursts.
    for i in range(127):
        t = round(rate * i * 0.086)
        seq += [
            (t, 3, 64, (127, 95, 72, 61, 50, 29, 0)[i % 7]),
            (t, 3, 67, 127 if i % 5 < 2 else 0),
            (t, 3, 66, 0),
        ]
        for k in range(21, 109):
            speed = 1 + (i + 11 * k) % 127
            lift = 1 + (37 * i + 71 * k) % 127
            length = (0, 0.001, 0.003, 0.010, 0.018, 0.034, 0.062, 0.085)[(i + k) % 8]
            seq += [(t, 1, k, speed), (t + round(rate * length), 2, k, lift)]
        if i % 3:
            seq += [(t + round(rate * 0.012), 3, 66, 127)]
    t = round(rate * 127 * 0.086)
    seq += [(t, 3, cc, 0) for cc in (64, 66, 67)]
    return sorted(seq, key=lambda a: a[0]), t + rate


def load():
    for rate in (44100, 48000, 96000):
        seq, frames = dense(rate)
        for wide in (0, 1):
            for chunk in (64, 1537):
                start = perf_counter()
                y = run(seq, frames, block=chunk, rate=rate, wide=wide)
                elapsed = perf_counter() - start
                peak = np.max(abs(y))
                assert peak < 0.9999, peak
                if chunk == 64:
                    z = y
                    error = 0.0
                else:
                    error = np.max(abs(z - y))
                    assert error == 0.0, (error, db(z - y))
                print(
                    "dense",
                    rate,
                    wide,
                    chunk,
                    len(seq),
                    round(peak, 5),
                    round(db(y), 4),
                    "end",
                    round(db(y[-rate // 10 :]), 4),
                    "max delta",
                    error,
                    "CPU wall/audio %",
                    round(100 * elapsed * rate / frames, 3),
                    flush=True,
                )


def handover():
    # Audible clicks caused by moving a control edge a single sample?
    worst = (-300.0, None)
    off = 12480

    def one(k, cc, depth, lift, n):
        seq = [
            (0, 1, k, 86),
            (2800, 3, cc, depth),
            (off, 2, k, lift),
            (off + n, 3, cc, 0),
        ]
        return run(seq, off + 12000, k=k, block=181)

    for k in (23, 60, 88, 90):
        for cc, depth in ((66, 127), (64, 127), (64, 64), (64, 35)):
            for lift in (1, 32, 62):
                hold = round(2160 * ((64 - lift) / 63) ** 1.5)
                for wait in (0, 1, hold - 1, hold, hold + 1, hold + 900):
                    a = one(k, cc, depth, lift, wait)
                    b = one(k, cc, depth, lift, wait + 1)
                    assert np.array_equal(a[: off + wait], b[: off + wait])
                    residual = db((a - b)[off : off + 12000])
                    if residual > worst[0]:
                        worst = residual, (k, cc, depth, lift, wait)
    print("largest 1-sample neighbour, 250 ms from key-up", worst, flush=True)


if __name__ == "__main__":
    load()
    handover()
