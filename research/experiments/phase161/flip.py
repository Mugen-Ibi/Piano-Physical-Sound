"""R161. F, S, C sign controls plus full path J on the R107 keys."""

import csv
import os
import sys
from hashlib import sha256
from pathlib import Path

import numpy as np
from shape import clock, envelope

from research.experiments.impact154.capture import LABEL
from research.framework.native import Engine


def run(library, output, table, check):
    with open(table, encoding="utf8") as stream:
        rows = [
            r for r in csv.DictReader(stream) if r["kind"] == "J" and r["clock"] == "H1" and r["win"] == "6"
        ]
    bank = np.load(check / "0.npz", allow_pickle=False)
    tones = {tuple(k): v for k, v in zip(bank["pairs"], bank["tones"])}
    assert len(tones) == 224 and {(int(r["k"]), int(r["v"])) for r in rows} <= set(tones)
    print(sha256(library.read_bytes()).hexdigest(), len(tones), len(rows))
    out = []
    with Engine(library, 48000) as p:
        for mode, group in enumerate(("J", "F", "S", "C")):
            os.environ[LABEL] = str(mode)
            controls = []
            y = {}
            for (k, v), ref in tones.items():
                x = p.tone(int(k), int(v), 0.5)
                assert np.all(np.isfinite(x)) and abs(x).max() < 0.68
                controls.append(np.max(np.abs(x - ref[: len(x)])))
                y[k, v] = x
            print(group, "peak residual", max(controls), "identical", sum(t == 0 for t in controls))
            if not mode:
                assert max(controls) == 0
            for r in rows:
                k, v = int(r["k"]), int(r["v"])
                f = 440 * 2 ** ((k - 69) / 12)
                z, times, pad = clock(y[k, v], 48000, f)
                times["launch"] = pad
                for m in envelope(z, 48000, times, f, pad, group):
                    out.append(dict(source=r["source"], k=k, v=v, **m))
            os.environ[LABEL] = "0"
            assert np.array_equal(p.tone(95, 100, 0.5), tones[95, 100][:24000])
    with open(output, "x", newline="", encoding="utf8") as stream:
        writer = csv.DictWriter(stream, fieldnames=out[0])
        writer.writeheader()
        writer.writerows(out)


if __name__ == "__main__":
    run(*(Path(p) for p in sys.argv[1:]))
