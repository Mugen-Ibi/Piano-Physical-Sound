"""Audit or stage the original A10b/c/d records. Never invokes build or timing."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT / "artifacts/architecture/receiver-archive"
PACKAGES = {
    "r1-portable.zip": "84b5ad29e2846d007f4b9dfd88f88d67b4fbf2bd6ae62133413aa101020440fe",
    "c1-d1-portable.zip": "87122c1e67e9e7fd87f8335dd9e9cc84f9195b9aac5bed28a09db013747e81a4",
}
PHASE = "e70b3a7ba179444e59c154f12d9f83783fa9e83b1d641240fd1f76db435d4b56"


def digest(data):
    return sha256(data).hexdigest()


def verify(path, expected):
    assert digest(path.read_bytes()) == expected, path


def package(filename):
    path = HERE / "snapshot" / filename
    verify(path, PACKAGES[filename])
    with zipfile.ZipFile(path) as z:
        data = {key: z.read(key) for key in z.namelist()}
        assert len(data) == len(z.namelist())
    if "original-sha256.txt" in data:
        lines = data.pop("original-sha256.txt").decode().splitlines()
        assert {line[66:]: line[:64] for line in lines} == {k: digest(v) for k, v in data.items()}
    return data


def profile(records, name, candidate, validation):
    table = json.loads(records[name + "/check/profile.json"])
    primary = []
    for row in table["rows"]:
        runs = row["raw"]
        assert all(len(v) == 11 and all(t > 0 and c > 0 for c, t in v) for v in runs.values())
        cycles = {k: median(c for c, _ in v) / 512 for k, v in runs.items()}
        percent = (cycles[candidate] / cycles["phase"] - 1) * 100
        assert cycles == row["cycles"] and percent == row["percent"]
        if row["count"] == 2 and row["n"] >= 63 and not row["mask"]:
            primary.append(percent)
    passed = sum(x < -5 for x in primary)
    assert len(table["rows"]) == 32 and len(primary) == 4 and primary == validation["primary"]
    assert passed == table["passed"] and (passed >= 3) == table["selected"] == validation["profile_selected"]
    print(name, candidate, "32 profile rows match,", passed, "of 4 below -5%")


def logs(data, name):
    def read(key):
        return json.loads(data[name + "/" + key])

    lock = read("A10/lock.json")
    assert lock["inputs"] == digest(data[name + "/A10/inputs.json"])
    validation = read("validated.json")
    for key, expected in validation["files"].items():
        assert digest(data[key]) == expected, key
    rows = []
    for width in (1, 2):
        log = data[f"{name}/wave{width}.jsonl"]
        passed = read(f"passed{width}.json")
        assert passed["identity"] == digest(data[name + "/identity.json"]) and passed["rows"] == digest(log)
        rows.extend(map(json.loads, log.splitlines()))
    if name == "r1":
        assert len(rows) == len({(x["id"], x["part"], x["v"]) for x in rows}) == 2282
        assert not any(x["count"] for x in rows if x["v"] == "phase")
        refs = json.loads(data["extra.json"])["sha"]
        extra = read("supplement.json")["rows"]
        assert len(extra) == 240 and all(x["sha"] == refs[x["id"]] and not x["count"] for x in extra)
        assert validation["internal"]["errors"] == 0
    else:
        assert len(rows) == len({x["id"] for x in rows}) == validation["full"] == 358
        tests = Counter()
        for row in rows:
            tests[row["id"].split("-")[0]] += len(row["checks"]) - 2
            assert all(x["count"] == 0 for x in row["checks"].values())
        assert tests == validation["tests"] and read("check/states.json") == validation["states"]
        profile(data, name, "route" if name == "c1" else "direct", validation)
    if name == "c1":
        assert not validation["profile_selected"] and name + "/result.json" not in data
        return
    formal = name + "/A10/formal/"
    result = read("result.json")
    assert read("A10/formal/run.json")["lock"] == lock
    for key in ["summary.csv", "comparison.csv", "audit.json", "run.json"]:
        assert digest(data[formal + key]) == result["files"][key]
    paired = read("paired.json")
    assert paired["source"] == result["files"]["raw.jsonl"]
    assert digest(data[name + "/paired.csv"]) == paired["table"]
    table = list(csv.DictReader(data[formal + "summary.csv"].decode().splitlines()))
    assert len(table) == 1728
    totals = {}
    for version in result["totals"]:
        group = [x for x in table if x["v"] == version and x["subset"] == "all"]
        assert len(group) == 160 and sum(int(x["count"]) for x in group) == 250368
        totals[version] = dict(misses=sum(int(x["miss"]) for x in group),
                               repeat=sum(int(x["miss"]) for x in group if x["id"].endswith("-repeat")))
    assert totals == result["totals"]
    print(name, "summary totals match", totals)


def stage(data, folder):
    """Restore the lab at its exact depth. Existing files must match byte for byte."""
    folder.mkdir(parents=True, exist_ok=True)
    for key, content in data.items():
        if "/" in key:
            continue
        target = folder / key
        if target.exists():
            verify(target, digest(content))
        else:
            with target.open("xb") as stream:
                stream.write(content)
    print("Lab inputs:", folder)


def main():
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", action="store_true", help="restore only lab inputs for future builds")
    parser.add_argument("--sources", action="store_true", help="regenerate engine variants using Git history")
    parser.add_argument("--originals", action="store_true", help="replay full local raw logs with NumPy")
    args = parser.parse_args()
    verify(HERE / "snapshot/phase.py.in", PHASE)
    b, cd = map(package, PACKAGES)
    for key in ("phase.diff", "extra.json", "probe.cpp", "threshold.inc"):
        assert b[key] == cd[key]
    assert cd["c1/identity.json"] == cd["d1/c-identity.json"]
    for name in ("r1", "c1", "d1"):
        logs(b if name == "r1" else cd, name)
    if args.stage or args.sources:
        stage(b, WORK / "lab")
        stage(cd, WORK)
    if args.sources or args.originals:
        WORK.mkdir(parents=True, exist_ok=True)
        scratch = Path(tempfile.mkdtemp(prefix="audit-", dir=WORK))
        print("Audit output:", scratch, flush=True)
        if args.originals:
            from originals import replay
        if args.sources:
            from sources import regenerate
            regenerate(b, cd, scratch)
        if args.originals:
            replay(b, cd, scratch)


if __name__ == "__main__":
    main()
