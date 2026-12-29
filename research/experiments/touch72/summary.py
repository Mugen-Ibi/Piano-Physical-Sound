"""Summarize the known 0.7.0 performance. Run at repository root on Windows x64."""
from collections import Counter, defaultdict
from csv import DictReader
from hashlib import file_digest
from math import isfinite
from pathlib import Path
import json
import sys


def sha(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def summary(folder):
    masters = json.loads(Path("distribution/masters/0.7.0.json").read_text("utf8"))["files"]
    score = Path("examples/moonlight-iii.piano")
    hashes = {"score": sha(score), "observed": sha(folder / "observed.wav"),
              "contacts_csv": sha(folder / "contacts.csv")}
    if hashes["observed"] != masters["Recordings/moonlight-iii.wav"] or hashes["score"] != masters[score.as_posix()]:
        raise ValueError("Score or observed WAV differs from 0.7.0")
    with (folder / "contacts.csv").open() as f:
        rows = [dict((k, v if k == "voice" else float(v)) for k, v in row.items()) for row in DictReader(f)]
    rows.sort(key=lambda r: r["frame"])
    lines = {i for i, s in enumerate(score.read_text("utf8").splitlines(), 1) if s.startswith("n ")}
    if len(rows) != 6532 or len(lines) != len(rows) or lines != {r["line"] for r in rows}:
        raise ValueError("Missing or duplicate attack")
    previous, beats, adjacent = {}, defaultdict(list), []
    for r in rows:
        if not all(isfinite(v) for k, v in r.items() if k != "voice"):
            raise ValueError("Nonfinite observation")
        if r["ref_delay_frames"] < 0 or min(r["ref_peak"], r["ref_impulse"]) <= 0:
            raise ValueError("Missing control contact")
        p = previous.get(r["key"])
        if p:
            adjacent.append((p, r))
        previous[r["key"]] = r
        beats[r["beat"]].append(r)
    chords = [g for g in beats.values() if len(g) > 1]
    pairs = [(p, r) for p, r in adjacent if r["frame"] - p["frame"] <= 9600]
    contrast = [(p, r) for p, r in pairs if max(p["ref_impulse"], r["ref_impulse"]) >=
                1.25 * min(p["ref_impulse"], r["ref_impulse"])]

    def reversed_pairs(group):
        return [[int(p["line"]), int(r["line"])] for p, r in group if
                (r["ref_impulse"] - p["ref_impulse"]) * (r["impulse"] - p["impulse"]) < 0]

    report = dict(sha256=hashes, attacks=len(rows), chords=len(chords), repeat_pairs=len(pairs),
                  contrast_pairs=len(contrast), reversed_impulse_pairs=reversed_pairs(contrast))
    # Post hoc sensitivity to the prespecified 25% contrast and 200 ms cutoff.
    small = [(p, r) for p, r in pairs if max(p["ref_impulse"], r["ref_impulse"]) <
             1.25 * min(p["ref_impulse"], r["ref_impulse"]) and p["ref_impulse"] != r["ref_impulse"]]
    slower = [(p, r) for p, r in adjacent if r["frame"] - p["frame"] > 9600 and
              max(p["ref_impulse"], r["ref_impulse"]) >= 1.25 * min(p["ref_impulse"], r["ref_impulse"])]
    report["post_hoc"] = dict(smaller_contrast_pairs=len(small), reversed_smaller=len(reversed_pairs(small)),
                              slower_contrast_pairs=len(slower), reversed_slower_lines=reversed_pairs(slower))
    for prefix in ("", "ref_"):
        report[prefix + "delay_frames"] = dict(sorted(Counter(int(r[prefix + "delay_frames"]) for r in rows).items()))
        report[prefix + "late_lines"] = [int(r["line"]) for r in rows if r[prefix + "delay_frames"] >= 240]
        report[prefix + "truncated_lines"] = [int(r["line"]) for r in rows if r[prefix + "truncated"]]
        report[prefix + "missing_lines"] = [int(r["line"]) for r in rows if r[prefix + "delay_frames"] < 0]

    for field in ("impulse", "peak"):
        def ratio(r):
            return r[field] / r["ref_" + field]

        def spread(g):
            low = min(map(ratio, g))
            return max(map(ratio, g)) / low if low > 0 else float("inf")

        def limits(group):
            return [[round(ratio(r), 6), int(r["line"])] for r in
                    (min(group, key=ratio), max(group, key=ratio))]

        worst = max(chords, key=spread)
        report[field] = dict(ratio_line=limits(rows), repeat_ratio_line=limits([r for _, r in pairs]),
                             double_or_half_lines=[int(r["line"]) for r in rows if not .5 < ratio(r) < 2],
                             max_spread=round(spread(worst), 6) if isfinite(spread(worst)) else None,
                             max_spread_lines=[int(r["line"]) for r in worst],
                             double_spread_chords=[[int(r["line"]) for r in g] for g in chords if spread(g) >= 2])
    return report


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    result = json.dumps(summary(folder), indent=2, allow_nan=False) + "\n"
    (folder / "summary.json").write_text(result, encoding="utf8", newline="\n")
    print(result, end="")
