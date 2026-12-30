"""R159. Independently shift the falling pedal by one sample each time."""

from functools import lru_cache

import numpy as np
import probe as api


def latch(k=72):
    for v in (64, 1):
        e = [(0, 1, k, 127), (0, 3, 66, 127), (480, 2, k, v), (4416, 3, 66, 0)]
        _a, s = api.run(e, 11000, 1, k, snap=True)
        print(
            "short+CC66",
            v,
            (s["f"][(s["f"] > 4416) & (s["lift"] == 0)][0] - 4416) / 48,
            "ms",
        )


def rail(v, cc, start):
    k = 60
    off = 9600

    @lru_cache(maxsize=4)
    def synth(n):
        e = [(0, 1, k, 80), (0, 3, 64, cc), (off, 2, k, v), (off + n, 3, 64, 0)]
        return api.run(e, off + 14400, k=k)[off:]

    def delta(i):
        x, y = synth(i), synth(i + 1)
        return (
            round(api.db(x - y), 4),
            i,
            round(api.db(x), 4),
            round(api.db(y), 4),
            round(np.max(abs(x - y)) * 1e6, 3),
        )

    report = [delta(i) for i in range(start - 6, start + 7)]
    print(
        "CC64",
        v,
        cc,
        "worst, sample, x,y,peak x10^6",
        max(report),
        "nominal",
        report[6],
        "median",
        np.median([r[0] for r in report]),
        flush=True,
    )


if __name__ == "__main__":
    latch()
    for v in (1,):
        for cc, center in ((96, 337), (64, 1963)):
            rail(v, cc, center)
