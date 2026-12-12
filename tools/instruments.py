"""Estimate the scale of inter-instrument differences for 8 matched pitches."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import numpy as np
import acoustics as a
from second_piano import NOTES, LAYERS


def observation(pair):
    midi, dynamic = pair
    name = NOTES[midi].replace("D#", "Eb").replace("F#", "Gb")
    fs, x, sha = a.iowa(name, dynamic, True)
    return dict(midi=midi, key=name, velocity=a.VELOCITIES[dynamic], dynamic=dynamic,
                **a.measure(fs, x, midi), sha256=sha)


def fetch():
    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = list(pool.map(observation, [(k,d) for k in NOTES for d in LAYERS]))
    if (a.DATA / "acoustic-c5-iowa.csv").exists():
        if [r["sha256"] for r in rows] != [r["sha256"] for r in a.read_results("c5-iowa")]:
            raise ValueError("recording has changed")
    else:
        a.serialize("c5-iowa", rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        fetch()
    tables = [a.read_results("c5-"+name) for name in ("iowa", "reference", "seventh", "ring")]
    kept = [[] for _ in tables]
    for observations in zip(*tables, strict=True):
        if any(r["cents"] is None or abs(r["cents"]) > 55 for r in observations[:2]):
            continue
        for field in ["B", *(f"h{i}_db" for i in range(1, 9))]:
            if any(row[field] is None for row in observations):
                for row in observations:
                    row[field] = None
        for dst, row in zip(kept, observations, strict=True):
            dst.append(row)
    for i, label in enumerate(["Steinway", "Yamaha"]):
        print("Reference", label, "| n, other recording, seventh, ring")
        metrics = [a.compare(kept[i], kept[j]) for j in [1-i,2,3]]
        for field in metrics[0]:
            data = np.array([m[field] for m in metrics])
            print(field, data.shape[1], *np.mean(data, axis=1).round(2))


if __name__ == "__main__":
    main()
