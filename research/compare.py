"""Pair existing study records without loading an instrument or opening audio.

python -m research.compare runA runB artifacts/change.json
"""
import argparse
import json
from pathlib import Path
import sys

from .framework import provenance as ledger

sys.path.insert(0, str(ledger.ROOT / "research/tools"))
import ensemble
import field_compare
import maps_compare
import paired_pedal


def check(ok, message):
    if not ok:
        raise ValueError(message)


def load_trial(name, root=ledger.RUNS):
    directory = ledger.location(name, root)
    end = ledger.verify(directory)
    start = json.loads((directory/"start.json").read_bytes())
    settings = start["settings"]
    result = json.loads((directory/end["output"]).read_bytes())
    check(name == start["experiment"] and result["engine"] == start["binary"]["sha256"],
          "Mismatched experiment or instrument")
    check(result["split"] == settings["split"], "Mismatched data split")
    if settings["method"] == "memory":
        check(result["render"] == settings["rendering"], "Mismatched renderer")
    else:
        check(settings["method"] == "cli" and "render" not in result, "Unexpected renderer")
    info = dict(id=name, trace=ledger.digest(directory/"finish.json"), report=end["output_sha256"],
                study=settings["study"], split=settings["split"], metric=settings["metric"],
                method=settings["method"], render=settings["rendering"], engine=result["engine"])
    if "variant" in settings:
        info["variant"] = settings["variant"]["patch_sha256"]
        info["revision"] = settings["variant"]["source"]["commit"]
    return result, info


def same(a, b, fields):
    for field in fields:
        check(a[field] == b[field], f"Incompatible {field}")


def cohort_scores(a, b, draws=field_compare.DRAW_COUNT):
    """All-key field and style-specific MAPS tables from pre-ledger reports."""
    same(a, b, ("split", "options"))
    if "bands_hz" in a:
        report = field_compare.build(a, b, draws, strata=False)
        return {p: group["all"] for p, group in report["results"].items()}
    report = maps_compare.compare(a, b, draws)
    return {p: dict(n=g["n"], flagged=g["flagged"], **g["all"])
            for p, g in report["results"].items() if "-" not in p}


def legacy_passages(data):
    """Recompute the summary of a historical two-engine PCD study."""
    check(tuple(r["id"] for r in data["details"]) == ensemble.SPLITS[data["split"]], "PCD order")
    check(data["summary"] == ensemble.summarize(data["details"]), "PCD summary")
    return data["summary"]


def passages(before, after):
    same(before, after, ("version", "split", "seconds", "analysis_rate", "window", "hop",
                         "band_edges_hz", "band_floor_db", "gate_db"))
    ids = [r["id"] for r in before["rows"]]
    expected = ensemble.SPLITS[{"dev": "dev", "check": "holdout"}[before["split"]]]
    check(tuple(ids) == tuple(expected), "Incomplete or duplicated passages")
    pairs = []
    for a, b in zip(before["rows"], after["rows"], strict=True):
        same(a, b, ("id", "notes", "clipped_overlaps", "active_frames", "frames", "wav_sha256",
                    "csv_sha256", "score_sha256", "reference"))
        check(a["candidate"]["errors"].keys() == b["candidate"]["errors"].keys(), "Different metrics")
        pairs.append(dict(baseline=a["candidate"], candidate=b["candidate"]))
    return dict(ids=ids, notes=sum(x["notes"] for x in before["rows"]), summary=ensemble.summarize(pairs),
                by_id={str(i): {k: [p["baseline"]["errors"][k], p["candidate"]["errors"][k]]
                                for k in p["candidate"]["errors"]} for i, p in zip(ids, pairs, strict=True)})


def pedals(before, after):
    same(before, after, ("version", "split", "probes", "broad", "bands"))
    check(before["reports"].keys() == after["reports"].keys() and before["reports"], "Velocity sets differ")
    expected = paired_pedal.GROUPS[before["split"]]
    result = {}
    for velocity, first in before["reports"].items():
        second = after["reports"][velocity]
        check(tuple(r["key"] for r in first["rows"]) == expected, "Incomplete or duplicated keys")
        for a, b in zip(first["rows"], second["rows"], strict=True):
            same(a, b, ("key", "source", "real"))
            check(a["source"] == paired_pedal.DIGEST[a["key"]], "Wrong take")
            check(len(a["model"]) == len(b["model"]) == len(a["real"]) == 2, "Missing pedal pair")
        check(first["summary"].keys() == second["summary"].keys(), "Missing window")
        windows = {}
        for window, groups in first["summary"].items():
            target = second["summary"][window]
            check(groups.keys() == target.keys(), "Missing selection")
            windows[window] = {}
            for group, a in groups.items():
                b = target[group]
                same(a, b, ("keys", "real"))
                stats = dict(keys=a["keys"])
                for field in ("mae", "dry_mae", "wet_mae"):
                    stats[field] = {k: [x, y, round(y - x, 9)]
                                    for k, x, y in zip(before["probes"], a[field], b[field], strict=True)}
                windows[window][group] = stats
        result[velocity] = windows
    return result


def compare(first, second, root=ledger.RUNS, *, draws=field_compare.DRAW_COUNT):
    a, left = load_trial(first, root)
    b, right = load_trial(second, root)
    same(left, right, ("study", "split", "metric", "method"))
    same(a, b, ("version", "split"))
    if left["method"] == "memory":
        same(left["render"], right["render"], ("api", "rate", "encoding", "backend"))
    study = left["study"]
    if study == "ensemble":
        result = passages(a, b)
        module = ensemble
    elif study == "paired":
        result = pedals(a, b)
        module = paired_pedal
    elif study == "maps":
        result = maps_compare.compare(a, b, draws)
        module = maps_compare
    elif study == "field":
        result = field_compare.build(a, b, draws)
        module = field_compare
    else:
        raise ValueError(f"Unknown study {study}")
    modules = [module] + ([field_compare] if study == "maps" else [])
    return dict(schema=1, before=left, after=right, comparison=ledger.digest(__file__),
                dependencies={m.__name__: ledger.digest(m.__file__) for m in modules}, result=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before")
    parser.add_argument("after")
    parser.add_argument("out", type=Path)
    parser.add_argument("--root", type=Path, default=ledger.RUNS)
    args = parser.parse_args()
    record = compare(args.before, args.after, args.root)
    ledger.write_new(args.out, record)
    print(record["before"]["study"], record["before"]["split"], args.out)
