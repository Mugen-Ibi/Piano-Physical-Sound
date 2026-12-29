"""Independent read-only review of the A10h formal capture. Standard library only."""

import hashlib
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

VERSIONS = ("base", "rest", "direct36", "clock")
PAIRS = (("base", "rest"), ("direct36", "clock"), ("base", "direct36"))
ORDERS = ((0, 1, 3, 2), (1, 2, 0, 3), (2, 3, 1, 0), (3, 0, 2, 1))
IDLE = {"idle", "idle_cc", "charged", "sweep"}


def change(a, b):
    return 100 * (b / a - 1)


def review(stage, results=None):
    if not __debug__:
        raise RuntimeError("Assertions required")
    folder = stage / "A10"
    raw = folder / "formal/raw.jsonl"
    meta = json.loads((folder / "formal/run.json").read_bytes())
    specs = (folder / "inputs.json").read_bytes()
    assert hashlib.sha256(specs).hexdigest() == meta["lock"]["inputs"]
    with raw.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    assert digest == "1a3f2a37f5707fcae265d9eb4667ab20d099db915cfdff8279a5e1109f5518d0"
    groups = json.loads(specs)
    assert len(groups) == len({g["id"] for g in groups}) == 208
    assert meta["qpc"] == 10_000_000 and meta["cpu"] == 2
    assert meta["lock"]["orders"] == list(map(list, ORDERS))
    random.Random(1073).shuffle(groups)
    output = {v: dict(counts=defaultdict(Counter), wins=Counter(), pcm_differences=0, entry={}) for _, v in PAIRS}
    with raw.open(encoding="utf8") as f:
        for index, g in enumerate(groups):
            events = Counter(e[0] // g["n"] for e in g["ev"])
            hashes = {}
            case = g["case"]
            active = any(e[1] == 1 and e[3] > 0 for e in g["before"])
            if active:
                assert not any(e[1:3] == [3, 120] for e in g["ev"])
            else:
                assert case in IDLE | {"burst", "sparse", "entry"}
            ratios = defaultdict(list)
            for rep in range(4):
                runs = {}
                for v in ORDERS[(index + rep) % 4]:
                    row = json.loads(next(f))
                    name = VERSIONS[v]
                    assert (row["id"], row["rep"], row["v"]) == (g["id"], rep, name)
                    assert row["sha"] == hashes.setdefault(name, row["sha"])
                    ts = runs[name] = row["times"]
                    assert len(ts) == g["calls"]
                    assert all(x > 0 and y > 0 and n == events[i] for i, (x, y, n) in enumerate(ts))
                for ref, v in PAIRS:
                    data = output[v]
                    a, b = runs[ref], runs[v]
                    if case in IDLE:
                        ratios[v].append([change(median(t[k] for t in a), median(t[k] for t in b)) for k in (0, 1)])
                    if case == "entry":
                        assert g["ev"] == [[128 * g["n"] + 17, 1, 60, 100]]
                        ratios[v].append([change(a[128][k], b[128][k]) for k in (0, 1)])
                    limit = g["n"] * meta["qpc"]
                    left = {i for i, t in enumerate(a) if t[0] * g["hz"] > limit}
                    right = {i for i, t in enumerate(b) if t[0] * g["hz"] > limit}
                    tally = Counter(
                        calls=len(a),
                        parent=len(left),
                        candidate=len(right),
                        both=len(left & right),
                        removed=len(left - right),
                        added=len(right - left),
                        added_event=sum(events[i] > 0 for i in right - left),
                        added_lower_cycles=sum(b[i][1] < a[i][1] for i in right - left),
                    )
                    tally[f"round_{rep}"] = len(right) - len(left)
                    for k in (
                        "all",
                        case,
                        "struck_before" if active else "no_strike_before",
                        "candidate_first" if list(runs).index(v) < list(runs).index(ref) else "parent_first",
                    ):
                        data["counts"][k].update(tally)
                    if case == "entry":
                        assert 128 not in left | right
            for ref, v in PAIRS:
                data = output[v]
                data["pcm_differences"] += int(hashes[ref] != hashes[v])
                if ratios[v]:
                    dt, dc = map(median, zip(*ratios[v]))
                    if case in IDLE:
                        data["wins"][f"{case}-{g['width']}"] += int(max(dt, dc) < -5)
                    else:
                        data["entry"][g["id"]] = [round(dt, 5), round(dc, 5), sum(t > 5 for t, _ in ratios[v])]
        assert next(f, None) is None
    # Compare against saved results only after the independent calculation.
    summary = json.loads((results or stage / "report/summary.json").read_bytes())
    for _, v in PAIRS:
        orig = summary["comparisons"][v]
        data = output[v]
        tally = data["counts"]["all"]
        assert [tally["parent"], tally["candidate"]] == orig["misses"]
        assert data["pcm_differences"] == len(orig["differences"])
        assert dict(data["wins"]) == {k: x["wins"] for k, x in orig["primary"].items()}
        assert 4 * tally["calls"] == summary["formal"]["callbacks"]
    return output


def archived():
    from zipfile import Path as ZPath, ZipFile

    folder = Path(__file__).resolve().parents[4] / "research/measurements/architecture"
    evidence = folder / "a10h-calls.zip"
    with evidence.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    if digest != "dea6afa7d0f8ddedec3d9dac3297c55c3dbb34015ec89234ef29fa3d5f2ae3e3":
        raise ValueError("Unexpected A10h archive")
    with ZipFile(evidence) as archive:
        return review(ZPath(archive), folder / "a10h-prelude.json")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: recount.py --archive | STAGE")
    result = archived() if sys.argv[1] == "--archive" else review(Path(sys.argv[1]))
    print(json.dumps(result, sort_keys=True, indent=2))
