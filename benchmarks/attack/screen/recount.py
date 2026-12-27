"""R41e. Recover the comparison from portable, lossless raw pairs without native artifacts."""

from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import product
from pathlib import Path

import numpy as np

ARMS = ("first", "predict", "refresh", "local", "self")
CASES = set(product((64, 88), (32, 64, 192), (0, 1, 2)))


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def check(blobs, report):
    digest = lambda data: sha256(data).hexdigest()
    begin = json.loads(blobs["start.json"])
    end = json.loads(blobs["end.json"])
    require(
        end == report["end"]
        and end["plan"] == digest(blobs["start.json"])
        and end["runs"] == digest(blobs["runs.jsonl"]),
        "Bad archive",
    )
    design = begin["design"]
    hashes = design["programs"]
    require(
        begin == dict(**report["start"], jobs=begin["jobs"])
        and hashes["self"] == hashes["base"]
        and design["seed"] == 4115
        and len(begin["jobs"]) == report["pairs"] == 720,
        "Unexpected study",
    )
    data = defaultdict(list)
    tags = Counter()
    pcm = {}
    samples = blobs["runs.jsonl"].splitlines()
    require(len(samples) == 1440 and end["hz"] > 0, "Launch count")
    for i, (case, arm, idx, order) in enumerate(begin["jobs"]):
        c = tuple(case)
        require(c in CASES and arm in ARMS and sorted(order) == sorted(("base", arm)), "Design")
        tags[c, arm, order[0]] += 1
        pair = {}
        for j, which in enumerate(order):
            row = json.loads(samples[2 * i + j])
            require(
                (i, which, hashes[which], end["hz"]) == (row["id"], row["arm"], row["exe"], row["hz"])
                and row["sha"] == pcm.setdefault(c, row["sha"]),
                "Unpaired signal or clocks",
            )
            a = np.asarray(row["raw"])
            require(
                a.ndim == 2 and len(a) == 7 and a.shape[1] >= 12 and a.dtype.kind == "i" and a.min() >= 0,
                "Incomplete timing",
            )
            pair[which] = np.column_stack((a[:, 0] + a[:, 2], a[:, 1] + a[:, 3], a[:, 8], a[:, 10]))
        data[arm, c].append((idx, np.stack([pair["base"], pair[arm]])))
    expected = {(case, arm, name): 4 for case in CASES for arm in ARMS for name in ("base", arm)}
    require(dict(tags) == expected and len(pcm) == 18, "Assignment count")
    table = {}
    for arm in ARMS:
        cases = {tuple(r["case"]): r for r in report["cases"][arm]}
        require(set(cases) == CASES and len(report["cases"][arm]) == 18, "Case mismatch")
        for c in CASES:
            cell = cases[c]
            rows = data[arm, c]
            require(sorted(i for i, _ in rows) == list(range(8)), "Trial ids")
            block = np.stack([x for i, x in sorted(rows)])
            for idx, name in enumerate(("baseline", "candidate")):
                late = block[:, idx, :, 1] * 96000 > c[1] * end["hz"]
                require(
                    cell[name]["late"] == int(late.sum())
                    and cell[name]["by_run"] == late.sum(axis=1).tolist()
                    and cell[name]["calls"] == 56,
                    "Deadline",
                )
            center = np.median(block[:, :, 1:, :], axis=2)
            difference = 100 * (center[:, 1] - center[:, 0]) / center[:, 0]
            middle = np.median(difference, axis=0)
            table[arm, c] = middle
            for idx, kind in enumerate(("cycles", "ticks", "transition_cycles", "tail_cycles")):
                computed = cell["changes"][kind]
                np.testing.assert_allclose(difference[:, idx], computed["ratios_pct"], atol=1e-11, rtol=1e-13)
                np.testing.assert_allclose(middle[idx], computed["median"], atol=1e-11, rtol=1e-13)
    results = {}
    ref = np.median([table["self", c][0] for c in CASES if c[2] != 2])
    for arm in ARMS:
        cycle = np.array([table[arm, c][0] for c in CASES if c[2] != 2])
        worst = np.max(np.stack([table[arm, c][[0, 2, 3]] for c in CASES]), axis=0)
        gain = np.median(cycle)
        improved = (cycle < 0).sum()
        require(min(abs(gain + 2), min(abs(worst - 3))) > 1e-10, "Check threshold with exact arithmetic")
        screen = improved >= 10 and gain <= -2 and gain < ref and max(worst) <= 3
        r = report["arms"][arm]
        require(
            bool(screen) == r["screen"]
            and int(improved) == r["improved"]
            and abs(gain - r["main_median"]) < 1.0e-11,
            "Screen discrepancy",
        )
        results[arm] = bool(screen)
    return results


NAMES = ("start.json", "runs.jsonl", "end.json")


def pack(root, dest):
    blobs = {n: (root / n).read_bytes() for n in NAMES}
    report = json.loads((root / "report.json").read_bytes())
    check(blobs, report)
    dest.mkdir(parents=True, exist_ok=False)
    for k, v in blobs.items():
        with (dest / (k + ".gz")).open("xb") as f:
            f.write(gzip.compress(v, mtime=0))


def unpack(dest):
    return {n: gzip.decompress((dest / (n + ".gz")).read_bytes()) for n in NAMES}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("report", type=Path)
    p.add_argument("--pack", type=Path)
    a = p.parse_args()
    if a.pack is not None:
        require((a.pack / "report.json").read_bytes() == a.report.read_bytes(), "Different report")
        pack(a.pack, a.archive)
    print(check(unpack(a.archive), json.loads(a.report.read_bytes())))
