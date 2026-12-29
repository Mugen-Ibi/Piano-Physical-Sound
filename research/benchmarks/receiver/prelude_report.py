"""A10h. Rejoin engine identities, matched rounds and callback traces."""

import argparse
import json
import random
from pathlib import Path

import numpy as np
import prelude as trial
from prelude import ledger, require

PRIMARIES = ("idle", "idle_cc", "charged", "sweep")
PAIRS = (("base", "rest"), ("direct36", "clock"), ("base", "direct36"))
QUALIFIERS = ("mean", "median", "p95", "p99", "p999", "maximum")


def signature(root, stage):
    trial.audit(root, stage)
    return {
        "lock": ledger.digest(stage / "A10/lock.json"),
        "inputs": ledger.digest(stage / "A10/inputs.json"),
        "analysis": ledger.digest(__file__),
    }


def evidence(stage, name):
    return {k: ledger.digest(stage / "A10" / name / k) for k in ("run.json", "overhead.json", "raw.jsonl")}


def stats(values):
    """Pooled sample and per-round distributions. Only the final axis is pooled."""
    a = np.asarray(values, dtype=np.float64)
    quantiles = np.quantile(a, (0.95, 0.99, 0.999), axis=-1, method="inverted_cdf")
    return np.stack([a.mean(axis=-1), np.median(a, axis=-1), *quantiles, a.max(axis=-1)], axis=-1)


def summarize(values, spec, freq):
    def summarize_one(x):
        clock, work = x[..., 0], x[..., 1]
        late = (clock * spec["hz"] > freq * spec["n"]).sum(axis=-1)
        return {
            "calls": x.shape[-2],
            "misses": late.tolist(),
            "us": stats(clock * 1.0e6 / freq).round(6).tolist(),
            "cycles": stats(work).round(6).tolist(),
        }

    return {"pooled": summarize_one(values.reshape(-1, 3)), "rounds": summarize_one(values)}


def compare(before, after):
    a, b = before["rounds"], after["rounds"]
    x, y = before["pooled"], after["pooled"]
    require(a["calls"] == b["calls"] and x["calls"] == y["calls"], "Different number of samples")
    info = {}
    for t in ("us", "cycles"):
        ar, br = np.array(a[t]), np.array(b[t])
        require(np.all(ar > 0) and np.all(br > 0), "Nonpositive times in nonempty bin")
        ratios = 100 * (br / ar - 1.0)
        info[t] = {
            "paired": np.median(ratios, axis=0).round(6).tolist(),
            "pooled": (100 * (np.array(y[t]) / np.array(x[t]) - 1.0)).round(6).tolist(),
            "improved": int((ratios[:, 1] < -5).sum()),
            "worse_median": int((ratios[:, 1] > 5).sum()),
            "worse_p99": int((ratios[:, 3] > 10).sum()),
        }
    flags = {
        "missed": y["misses"] > x["misses"],
        "median": y["us"][1] > 1.05 * x["us"][1],
        "p99": y["us"][3] > 1.1 * x["us"][3],
    }
    trials = [c - d for c, d in zip(b["misses"], a["misses"], strict=True)]
    return dict(
        **info,
        calls=x["calls"],
        misses=[x["misses"], y["misses"]],
        deltas=trials,
        increased=sum(d > 0 for d in trials),
        flags=flags,
    )


def subsets(spec, counts):
    groups = {"all": counts >= 0, "event": counts > 0, "plain": counts == 0}
    if spec["case"] == "entry":
        index = np.arange(spec["calls"])
        groups.update(
            pre=index < 128, strike=index == 128, following=(index >= 129) & (index < 133), held=index >= 133
        )
    return {k: v for k, v in groups.items() if v.any()}


def decode(log, spec, index, count):
    key, calls = spec["id"], spec["calls"]
    events = np.bincount([item[0] // spec["n"] for item in spec["ev"]], minlength=calls)
    current = {v: [] for v in trial.VERSIONS}
    hashes = {}
    for rep in range(count):
        for version in trial.ORDERS[(index + rep) % 4]:
            row = json.loads(next(log))
            tag = trial.VERSIONS[version]
            require(row["rep"] == rep and row["v"] == tag and row["id"] == key, "Unexpected order")
            digest = row["sha"]
            require(len(digest) == 64 and digest == hashes.setdefault(tag, digest), "Waveforms vary")
            data = np.asarray(row["times"], dtype=np.int64)
            require(
                data.shape == (calls, 3) and (data >= 0).all() and np.array_equal(data[:, 2], events),
                "Different calls, events or timings",
            )
            current[tag].append(data)
    for a, b in trial.models.IDLE.items():
        require(hashes[a] == hashes[b], "Changed PCM between matched variants")
    return {v: np.stack(data) for v, data in current.items()}, hashes, events


def verify(root, stage, name, detailed=False):
    lock, groups = trial.audit(root, stage)
    folder = stage / "A10" / name
    stamp = evidence(stage, name)
    meta = json.loads((folder / "run.json").read_bytes())
    formal = name == "formal"
    require(
        meta["mode"] == ("run" if formal else "smoke")
        and meta["cpu"] == trial.CPU
        and meta["lock"] == lock
        and meta["qpc"] > 0,
        "Unexpected clock or plan",
    )
    freq = meta["qpc"]
    overhead = np.asarray(json.loads((folder / "overhead.json").read_bytes()), dtype=np.int64)
    require(
        overhead.shape == (4096, 3) and (overhead >= 0).all() and (overhead[:, 2] == 0).all(),
        "Unexpected counter sample",
    )
    if formal:
        random.Random(trial.SEED).shuffle(groups)
    else:
        groups = [
            g for g in groups if (g["hz"], g["n"], g["phase"]) == (48000, 127, 3) and g["case"] in trial.SMOKE
        ]
    require(len(groups) == (208 if formal else 10), "Incomplete test plan")
    trials, calls = 0, 0
    detail = {}
    with (folder / "raw.jsonl").open(encoding="utf8") as log:
        for i, spec in enumerate(groups):
            arrays, hashes, events = decode(log, spec, i, 4 if formal else 1)
            trials += sum(len(matrix) for matrix in arrays.values())
            calls += sum(matrix.size // 3 for matrix in arrays.values())
            if detailed:
                result = detail[spec["id"]] = {"pcm": hashes, "sections": {}}
                for kind, mask in subsets(spec, events).items():
                    sums = {v: summarize(x[:, mask], spec, freq) for v, x in arrays.items()}
                    pairs = {b: compare(sums[a], sums[b]) for a, b in PAIRS}
                    result["sections"][kind] = {"versions": sums, "versus": pairs}
        require(next(log, None) is None, "Trailing records")
    require(trials == (3328 if formal else 40) and stamp == evidence(stage, name), "Incomplete recording")
    return {
        "id": name,
        "trials": trials,
        "callbacks": calls,
        "hz": freq,
        "cpu": meta["cpu"],
        "started": meta["start"],
        "host": meta["system"],
        "evidence": stamp,
        "overhead": [float(np.median(t)) for t in overhead[:, :2].T],
        "records": detail,
    }


def screen(records):
    result = {}
    for ref, variant in PAIRS:
        profiles = {k: v["sections"]["all"]["versus"][variant] for k, v in records.items()}
        pairs = {}
        for case in PRIMARIES:
            for width in ("1", "2"):
                selected = [
                    v for k, v in profiles.items() if k.split("-")[1] == width and k.split("-")[-1] == case
                ]
                require(len(selected) == 8, "Different number of idle cases")
                wins = sum(all(r[t]["paired"][1] < -5 for t in ("us", "cycles")) for r in selected)
                pairs[f"{case}-{width}"] = {
                    "wins": wins,
                    "paired_median": [
                        round(float(np.median([r[t]["paired"][1] for r in selected])), 6)
                        for t in ("us", "cycles")
                    ],
                    "passed": wins >= 6,
                }
        warnings, recurring = {}, {}
        for k, v in profiles.items():
            alarms = [field for field, on in v["flags"].items() if on]
            if alarms:
                warnings[k] = alarms
            repeated = {
                "missed": v["increased"],
                "median": v["us"]["worse_median"],
                "p99": v["us"]["worse_p99"],
            }
            hit = [flag for flag, count in repeated.items() if count >= 2]
            if hit:
                recurring[k] = hit
        summary = {
            "ref": ref,
            "primary": pairs,
            "warnings": warnings,
            "repeated": recurring,
            "eligible": all(p["passed"] for p in pairs.values()) and not recurring,
            "differences": [k for k, v in records.items() if v["pcm"][ref] != v["pcm"][variant]],
            "misses": [sum(v["misses"][j] for v in profiles.values()) for j in (0, 1)],
            "where_new": [k for k, v in profiles.items() if v["misses"][0] == 0 < v["misses"][1]],
            "entry": {
                k: {
                    kind: v["sections"][kind]["versus"][variant]
                    for kind in ("pre", "strike", "following", "held")
                }
                for k, v in records.items()
                if k.endswith("-entry")
            },
        }
        if variant == "direct36":
            summary.pop("eligible")  # reference contrast, not a supported prelude comparison
        result[variant] = summary
    return result


def analyze(root, stage, directory):
    stamp = json.loads((stage / "done.json").read_bytes())
    require(stamp["inputs"] == signature(root, stage), "Experiment code or schedule changed")
    smoke = verify(root, stage, "preflight")
    formal = verify(root, stage, "formal", detailed=True)
    require(stamp["raw"] == {"preflight": smoke["evidence"], "formal": formal["evidence"]}, "Changed captures")
    records = formal.pop("records")
    summary = screen(records)
    directory.mkdir()
    ledger.write_new(directory / "detail.json", records)
    out = {
        "id": "A10h",
        "schema": 1,
        "method": ledger.digest(__file__),
        "inputs": stamp,
        "quantiles": QUALIFIERS,
        "preflight": smoke,
        "formal": formal,
        "comparisons": summary,
        "detail": ledger.digest(directory / "detail.json"),
        "lock": json.loads((stage / "A10/lock.json").read_bytes()),
    }
    ledger.write_new(directory / "summary.json", out)
    for name, s in summary.items():
        print(
            name,
            s["misses"],
            [v["wins"] for v in s["primary"].values()],
            len(s["differences"]),
            len(s["warnings"]),
            len(s["repeated"]),
            s.get("eligible"),
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("stage", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    analyze(args.root, args.stage, args.out)
