"""Negative controls and a separate closure test before the fixed output gain."""
import json
import sys

import numpy as np

from .analyze import FRAMES, decision, digest, directory, measure, read, require, write_new


def reject(record, reason, edit):
    damaged = record.copy()
    edit(damaged)
    try:
        measure(damaged)
    except ValueError as exc:
        require(reason in str(exc), f"wrong reason for rejection: {exc}")
        return reason
    raise ValueError(f"accepted corrupted record: {reason}")


def verify(root, reference=None):
    checks, errors, peaks, hashes = [], [], [], {}
    for name in ("control", "curve"):
        data = read(root / name)
        hashes[name] = digest(root / name / "trace.bin")
        if reference is not None:
            read(reference / name)
            require(hashes[name] == digest(reference / name / "trace.bin"), "native rebuild mismatch")
        for r in data.flat:
            samples = r["trace"][:, :10].astype(float).reshape(FRAMES, 5, 2)
            # Add in a different order than the statistics and before 0.70 gain.
            full, wire, rail, box, near = samples.transpose(1, 0, 2)
            d = (near + box) + (rail + wire) - full
            errors.append(float(np.sqrt((d*d).sum() / (full*full).sum())))
            peaks.append(float(np.max(np.abs(d)) / np.max(np.abs(full))))
        good = data[92-21, 0]
        measure(good)

        def swap(r):
            r["trace"][:, 2:4] = r["trace"][:, 3:1:-1].copy()

        def shift(r):
            r["trace"][:, 8:10] = np.roll(r["trace"][:, 8:10], 1, axis=0)

        def overload(r):
            r["trace"][0, :2] += 2
            r["trace"][0, 2:4] += 2
            r["out"][0] = r["trace"][0, :2] * np.float32(.70)

        cases = [("nonfinite", lambda r: r["trace"][0].fill(np.nan)),
                 ("output stage", lambda r: r["out"].fill(0)),
                 ("near support", lambda r: r["trace"][:, 8:10].fill(0)),
                 ("contact force", lambda r: r["trace"][:, -1].fill(0)),
                 ("decomposition", swap), ("decomposition", shift), ("nonlinear limiter", overload)]
        checks.extend(reject(good, reason, change) for reason, change in cases)
    require(max(errors) < 1e-4 and max(peaks) < 1e-4, "pre-gain closure")
    # Strictly greater than both thresholds. Exactly half is not a majority.
    test = decision({"full": np.array([0., .5, 0., 0.]), "wire": np.array([.1, .25, .11, .12])})
    require(test["above"] == 2 and not test["majority"], "strict decision boundary")
    result = dict(max_pre_gain_rms=max(errors), max_pre_gain_peak=max(peaks), rejections=checks,
                  hashes=hashes, script=digest(__file__), paired_rebuild=reference is not None)
    if reference is not None:
        for f in ("summary.json", "supplement.json", "detail.json"):
            old = json.loads((reference / f).read_bytes())
            new = json.loads((root / f).read_bytes())
            selected = ("low", "mid", "high") if f == "summary.json" else ("keys",)
            require(all(old[key] == new[key] for key in selected), f"independent rerun mismatch: {f}")
        require(digest(root / "detail/detail.bin") == digest(reference / "detail/detail.bin"), "detail rerun")
    return result


if __name__ == "__main__":
    root = directory(sys.argv[1])
    report = verify(root, directory(sys.argv[2]) if len(sys.argv) == 3 else None)
    path = root / ("rebuild.json" if report["paired_rebuild"] else "guards.json")
    if path.exists():
        require(json.loads(path.read_bytes()) == report, "guard results changed")
    else:
        write_new(path, report)
    print(report)
