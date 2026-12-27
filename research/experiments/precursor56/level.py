"""Inspect actual delivered PCM and the synthetic background before the action."""

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np

from . import listen as z


def levels(root):
    stats = defaultdict(list)
    manifest = z.h.read(root / "sealed.json")
    z.require(manifest["id"] == "R56a", "Run")
    for session, items in manifest["sessions"].items():
        for i, item in enumerate(items, 1):
            if item["kind"] != "primary" or item["order"]:
                continue
            clip = root / "public" / session / f"{i:03d}.wav"
            z.require(z.p.digest(clip) == item["sha256"], "Identity")
            a = np.frombuffer(clip.read_bytes(), dtype="<i2", offset=44).astype(float).reshape(-1, 2)
            for pos, x in zip("AB", (a[: z.st.N], a[-z.st.N :]), strict=True):
                key = (item["window"], "recording" if pos == item["key"] else "current", item["id"][0])
                marker = abs(x[: 115 * z.TICK]).max()
                start, stop = z.WINDOWS[item["window"]]
                head = (520 + (-40 if start == -240 else start)) * z.TICK
                seg = x[head : head + (stop - start) * z.TICK] / marker
                stats[key].append((abs(seg).max(), np.sqrt(np.mean(seg**2))))
    for key, values in sorted(stats.items()):
        v = np.array(values)
        z.require(v.shape == (16, 2), "Stratum")
        with np.errstate(divide="ignore"):
            db = 20 * np.log10(np.median(v, axis=0))
        print(key, (v[:, 0] == 0).sum(), "silent, median peak and RMS (dB)", db.round(2))


def prefix(source):
    batch, meta = z.h.provenance(source / "engines", z.g.SUITE, "control", "NO")
    z.require(meta["engine"]["model"]["source"] == z.g.PARENT, "Baseline")
    for pair in z.m.select().values():
        for row in pair.values():
            _, (y, fs, t) = z.b.timeline(batch, row)
            n = round((t - 0.205) * fs)
            test = z.h.pcm.legacy(np.zeros((n, 2), dtype=np.float32))[1]
            z.require(n > 0 and np.array_equal(y[:n], test), "Unexpected signal before strike")
    print("All 32 prefixes through M1 -205 ms reproduced with zero input to the writer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("session", type=Path)
    args = parser.parse_args()
    levels(args.session)
    prefix(args.source)
