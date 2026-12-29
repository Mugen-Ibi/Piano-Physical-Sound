"""R57k, post-hoc. Extract motion on the PCM actually available to each C trial."""

import argparse
import json
from pathlib import Path

import numpy as np

from research.experiments.beats57 import recovery as rec
from research.experiments.listening import stimuli as st
from research.experiments.strike48.cohort import p, require

RUNS = {
    "e57": ("full", 18, "6408092a83b54e39768e8ce781857f2f274b94f5bf045b288f540354cbb387dc"),
    "h57": ("wide", 12, "562c818a097dc101a738689a888c5b3351143068ba4f48710ad3a0c1cb0d3950"),
}
DURATION = 240


def features(data, key):
    c = rec.CENTERS[rec.CENTERS + DURATION / 2 <= st.SECONDS * 1000]
    require(c[-1] == 1480, "Horizon")
    z = rec._bins(data, st.RATE, 0, rec.frequencies(key), DURATION, c)
    y = 10 * np.log10(np.mean(abs(z) ** 2, axis=2) + 1e-24)
    rise = y - np.minimum.accumulate(y, axis=0)
    high = slice(4, 12)
    fraction = 10 ** (0.1 * (y[0] - y[0].max()))
    # Normalize each partial to itself, not each frame to a changing sum.
    return {
        "initial": (y[0] - y[0].max()).tolist(),
        "highFraction": float(fraction[high].sum() / fraction.sum()),
        "relative": (y - y[0]).tolist(),
        "recovery": rise.max(0).tolist(),
        "peak": c[rise.argmax(0)].tolist(),
    }


def arms(original, trial, count, digest):
    manifest = original / "sealed.json"
    data = json.loads(manifest.read_bytes())
    sessions = data["sessions"]
    # A new preparation changes the timestamp. Bind every stimulus and its
    # assignment to the archived challenge instead of comparing timestamps.
    if p.digest(manifest) != digest:
        suffix = "e" if trial == "full" else "h"
        table = p.ROOT / f"research/measurements/rd07/wound57-{suffix}.jsonl"
        require(
            p.digest(table)
            == {
                "e": "78cea249c7b0645b369aa3cec643c4d2616dd9289b51a704f17ead45ce3f3e3d",
                "h": "e2aa79963ef7dfe1a55158614d4881d9f1bef8c6aad7fe8fa2d04253e296c10a",
            }[suffix],
            "Ledger",
        )
        obs = {(x["session"], x["index"]): x for x in map(json.loads, table.read_bytes().splitlines())}
        require(len(obs) == sum(map(len, sessions.values())), "Responses")
        for session, items in sessions.items():
            for i, case in enumerate(items, 1):
                row = obs[session, i]
                require(
                    all(row.get(k) == case.get(k) for k in ("id", "midi", "mode", "kind", "second", "sha256")),
                    "Assignment",
                )
    first = {}
    for j, (session, rows) in enumerate(sessions.items()):
        for i, row in enumerate(rows, 1):
            if row["kind"] != "primary":
                continue
            name = row["id"]
            require(row["mode"] == "C" and row["window"] == "first", "Question")
            src = original / "public" / session / f"{i:03d}.wav"
            require(p.digest(src) == row["sha256"], "Source")
            pcm = np.frombuffer(src.read_bytes(), dtype="<i2", offset=44).reshape(-1, 2)
            require(len(pcm) == 3 * st.N + 2 * st.PAUSE, "Duration")
            a = st.N + st.PAUSE
            ref, u, v = pcm[: st.N], pcm[a : a + st.N], pcm[2 * a :]
            x, y = (u, v) if row["second"] == "B" else (v, u)
            tag = (ref.tobytes(), x.tobytes(), y.tobytes())
            if j:
                require(first.pop(name) == (tag, {"A": "B", "B": "A"}[row["second"]]), "Order")
                continue
            first[name] = (tag, row["second"])
            k = row["midi"]
            yield {
                "id": name,
                "key": k,
                "candidate": trial,
                "identity": row["sha256"],
                **{
                    l: features(w.astype(float) / 32768.0, k)
                    for l, w in zip(("real", "control", trial), (ref, x, y), strict=True)
                },
            }
        if j == 0:
            require(len(first) == count, "Count")
    require(not first, "Missing reversals")


def collect(rows, arm, field):
    return np.array([r[arm][field] for r in rows])


def main(root, out):
    rows = [r for run, args in RUNS.items() for r in arms(root / run, *args)]
    require(len(rows) == 30, "Cases")
    scripts = {
        Path(x).relative_to(p.ROOT).as_posix(): p.digest(x) for x in (__file__, rec.__file__, st.__file__)
    }
    document = {"id": "R57k", "scripts": scripts, "seals": {k: v[2] for k, v in RUNS.items()}, "rows": rows}
    if not out.exists():
        p.write_new(out, document)
    require(json.loads(out.read_bytes()) == document, "Replay")
    print(p.digest(out))
    for trial, _, _ in RUNS.values():
        for k in sorted({r["key"] for r in rows if r["candidate"] == trial}):
            values = [r for r in rows if r["candidate"] == trial and r["key"] == k]
            require(len(values) == 3, "Levels")
            for arm in ("real", "control", trial):
                d = np.abs(collect(values, arm, "relative") - collect(values, "real", "relative"))
                recs = collect(values, arm, "recovery")
                print(
                    k,
                    arm,
                    np.round(
                        [
                            np.median(recs[:, 1:4]),
                            np.median(recs[:, 4:]),
                            np.mean(d[:, :, 1:4]),
                            np.mean(d[:, :, 4:]),
                            np.median(collect(values, arm, "highFraction")) * 100,
                        ],
                        2,
                    ),
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    main(args.root, args.out)
