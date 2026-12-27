"""R56a. Check arm balance, reversed PCM and lack of out-of-window waveform leakage."""

import json
import sys
from collections import Counter
from pathlib import Path

import numpy as np

from . import listen as z


def main(root):
    for fs in (44100, 48000):
        x = np.random.default_rng(1024).normal(size=(2 * fs, 2))
        for start in np.arange(0.65, 0.6502, 0.000016):
            y = x.copy()
            y[round((start - 0.005) * fs) : round(start * fs)] = 1e4

            # The specified global gain may depend on later parts of the signal.
            # Test only for a change in waveform, divided by its peak.
            def normalized(v, start=start, fs=fs):
                q = z.parts(v, fs, start)["before"][480 * z.TICK : 515 * z.TICK]
                return q / abs(q).max()

            z.require(abs(normalized(x) - normalized(y)).max() < 1e-10, "Pre-echo")
    data = json.loads((root / "sealed.json").read_bytes())
    pairs = {}
    # A sorted JSON map puts j100 before j99. Reassemble in experimental order.
    for code in sorted(data["sessions"], key=lambda k: int(k[1:])):
        r = data["sessions"][code]
        counts = Counter()
        for i, item in enumerate(r, 1):
            if item["kind"] != "primary":
                continue
            row = item["id"]
            counts[row[:4], item["key"]] += 1
            clip = root / "public" / code / f"{i:03d}.wav"
            z.require(z.p.digest(clip) == item["sha256"], "Missing or changed")
            pcm = np.frombuffer(clip.read_bytes(), dtype="<i2", offset=44).reshape(-1, 2)
            a, b = pcm[: z.st.N], pcm[-z.st.N :]
            z.require(np.array_equal(a[: 115 * z.TICK], b[: 115 * z.TICK]), "Marker")
            name = (item["window"], row)
            one = (a.tobytes(), b.tobytes(), item["key"])
            if item["order"] == 0:
                z.require(name not in pairs, "Duplicate")
                pairs[name] = one
            else:
                flipped = (one[1], one[0], z.g.choice.reverse(one[2]))
                z.require(pairs[name] == flipped, "Unbalanced order")
                pairs[name] = None
        z.require(len(counts) == 8 and set(counts.values()) == {2}, "Trials")
    z.require(len(pairs) == 128 and not any(pairs.values()), "Unpaired")
    print("Verified", len(pairs), "pairs and 2 causal filters")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
