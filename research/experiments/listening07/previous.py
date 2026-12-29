"""Measure what survived the e107 mono path. The published beta.1 Listening kit is enough.

With --packets, also authenticate the original mono WAVs and check reconstruction
to within one PCM16 step (the distributed stereo fades are requantized to PCM24).
"""

import argparse
import hashlib
import json
import wave
from pathlib import Path

import numpy as np
from scipy.signal import butter, resample_poly, sosfilt

from research.experiments.demo07.panels import CUTS, PROBE

from .blind import RATE, clip, energy

E107 = Path(__file__).resolve().parents[2] / "measurements/demo07/e107.jsonl"


def db(power):
    return 10 * np.log10(max(np.mean(np.square(power)), 1e-30))


def authenticate(root, row, versions):
    file = root / row["session"] / f"{row['index']:03}.wav"
    if hashlib.sha256(file.read_bytes()).hexdigest() != row["sha256"]:
        raise ValueError("Original packet differs from e107")
    order = [row["identity"][k] for k in row["order"]]
    expected = np.concatenate([versions[k] for k in order])
    with wave.open(str(file), "rb") as stream:
        if stream.getparams()[:4] != (1, 2, 24000, len(expected)):
            raise ValueError("Wrong packet size or format")
        actual = np.frombuffer(stream.readframes(len(expected)), dtype="<i2")
    if np.max(abs(expected - actual)) > 1:
        raise ValueError("Reconstructed panel diverges from e107")


def inspect(kit, packets=None):
    cat = json.loads((kit / "catalog.json").read_bytes())
    primary = [r for r in map(json.loads, E107.read_bytes().splitlines()) if r["kind"] == "primary"]
    results = []
    band = butter(4, (3500, 8500), btype="bandpass", fs=RATE, output="sos")
    for song, indices in PROBE.items():
        masters = [cat[song]["versions"][v] for v in ("old", "base")]
        target = min(.08, min(m["k_rms"] / m["peak"] for m in masters) * .78)
        gains = [target / m["k_rms"] for m in masters]
        for i in indices:
            rows = [r for r in primary if r["id"] == song and r["bars"] == list(CUTS[song][i])]
            orders = [" ".join(r["identity"][k] for k in r["order"]) for r in rows]
            if sorted(orders) != ["base old", "old base"]:
                raise ValueError("Expected reversed pair")
            data, mono = [], {}
            for label, g in zip(("old", "base"), gains, strict=True):
                meta = cat[song]["scenes"][i]["tracks"][label]
                path = kit / meta["url"]
                if hashlib.sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
                    raise ValueError(f"Stereo track changed: {path.name}")
                pcm = clip(path, 0., meta["frames"] / RATE)
                data.append(pcm * g)
                mono[label] = np.rint(resample_poly(pcm.mean(axis=1), 1, 2) * g * 32767)
            if packets:
                for r in rows:
                    authenticate(packets, r, mono)
            a, b = data
            aa, bb = mono.values()
            err = b - a
            stats = {
                "seconds": len(a) / RATE,
                "master_trim_db": db(gains[1]) - db(gains[0]),
                "local_k_change_db": 10 * np.log10(energy(b) / energy(a)),
                "residual_stereo_db": db(err) - db(a),
                "residual_mono_db": db(bb - aa) - db(aa),
                "residual_side_percent": 100 * np.mean((err[:, 0] - err[:, 1]) ** 2) / (4 * np.mean(err**2)),
                "treble_change_db": db(sosfilt(band, b, axis=0)) - db(sosfilt(band, a, axis=0)),
            }
            results.append({"id": song, "scene": i + 1, "bars": list(CUTS[song][i]),
                            "answers": "".join(r["answer"] for r in rows),
                            "last": rows[0]["last"], **{k: round(float(v), 5) for k, v in stats.items()}})
    if len(results) * 2 != len(primary):
        raise ValueError("Incomplete panel coverage")
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("kit", type=Path)
    ap.add_argument("--packets", type=Path, help="Path to the original e107/public (optional)")
    for sample in inspect(**vars(ap.parse_args())):
        print(json.dumps(sample, separators=(",", ":")))
