"""Replay A10e. Store immutable per-binary records and a compact comparison."""

import argparse
import json
from itertools import product
from pathlib import Path

from research.experiments import prefix
from research.framework import provenance as ledger

BINARIES = {
    "r31p": (
        "p31/win/Release/atelier_engine.dll",
        "a0b3cc6bdbdae4d2db09412b3de96d078b68d8bdbfba4637436549543ee29d06",
    ),
    "r39q": (
        "s39/win/Release/atelier_engine.dll",
        "cd455a444c1f651a8fb7f045db4583d543caa237fa80e871f92962c7f3181b81",
    ),
    "base": ("receiver-c/d1/base.dll", "843011081da99f1699ae428c1461d25f2b54decd680773996c0ea8fbb2db537d"),
    "direct": ("receiver-c/d1/direct.dll", "fe61920ba5a571c84f44787908e79846c43938cc720d3534b417c5fa86df469b"),
}


def check(result):
    if result["experiment"] != "A10e" or result["schema"] != 1 or result["threshold"] != prefix.LIFT:
        raise ValueError("Unexpected protocol")
    rows = result["records"]
    if len(rows) != 64 or len(result["levels"]) != 8 or result["summary"] != prefix.summarize(rows):
        raise ValueError("Incomplete result")
    for rate, backend in product(prefix.RATES, prefix.BACKENDS):
        group = f"{rate}-{backend}"
        lift = result["levels"][group]
        if (
            not lift["before"] <= prefix.LIFT < lift["after"]
            or not 0 <= lift["offset"] < 4096
            or lift["phase"] != lift["offset"] % 64
        ):
            raise ValueError("Invalid threshold crossing")
        for seconds, strike, cc in product(prefix.SECONDS, (False, True), (0, 127)):
            row = rows[f"{group}-{seconds}-{int(strike)}-{cc}"]
            t = rate * seconds
            cut = t + lift["offset"]
            if (row["t"], row["strike"], row["cc64"], row["cut"], row["frames"]) != (
                t,
                strike,
                cc,
                cut,
                cut + prefix.TAIL,
            ):
                raise ValueError("Wrong setting")
            if set(row["checks"]) != set(prefix.CHECKS):
                raise ValueError("Incomplete comparisons")
            full, split, packet = row["sha256"]
            checks = row["checks"]
            if (
                (full == split) != (checks["cut_prefix"]["count"] + checks["cut_suffix"]["count"] == 0)
                or (full == packet)
                != (checks["packet_prefix"]["count"] + checks["packet_suffix"]["count"] == 0)
                or (split == packet) != (checks["cut_vs_packet"]["count"] == 0)
            ):
                raise ValueError("Wave hash and comparison disagree")
            for key, check_row in checks.items():
                lo = cut if key.endswith("suffix") else 0
                hi = cut if key.endswith("prefix") else cut + prefix.TAIL
                if check_row["count"] and not (
                    0 < check_row["count"] <= 2 * (hi - lo)
                    and lo <= check_row["first"] <= check_row["last"] < hi
                ):
                    raise ValueError("Wrong comparison interval")


def compare(left, right):
    if (left["levels"], left["hashes"], left["inputs"]) != (right["levels"], right["hashes"], right["inputs"]):
        raise ValueError("Different lift grid or analysis")
    return {
        mode: [k for k, r in left["records"].items() if r["sha256"][idx] != right["records"][k]["sha256"][idx]]
        for idx, mode in enumerate(left["hashes"])
    }


def audit(folder, paths):
    data = {}
    for name, dll in paths.items():
        result = json.loads((folder / (name + ".json")).read_bytes())
        check(result)
        if result["binary"]["sha256"] != ledger.digest(dll):
            raise ValueError("Engine identity changed")
        data[name] = result
    return {
        "id": "A10e",
        "schema": 1,
        "sources": data["r31p"]["inputs"],
        "audit": ledger.digest(__file__),
        "levels": data["r31p"]["levels"],
        "records": {
            name: {
                "original": result["binary"]["sha256"] == BINARIES[name][1],
                "binary": result["binary"],
                "version": result["version"],
                "record": ledger.digest(folder / (name + ".json")),
                "started": result["started"],
                "seconds": result["seconds"],
                "summary": result["summary"],
                "early": [k for k, row in result["records"].items() if row["before_cc"]],
                "changed": {
                    k: {c: v for c, v in row["checks"].items() if v["count"]}
                    for k, row in result["records"].items()
                    if any(v["count"] for v in row["checks"].values())
                },
            }
            for name, result in data.items()
        },
        "different": {
            f"{a}-{b}": compare(data[a], data[b])
            for a, b in [("r31p", "r39q"), ("r31p", "base"), ("base", "direct")]
        },
        "host": ledger.environment(),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--root", type=Path, default=ledger.ROOT / "artifacts/architecture")
    p.add_argument("--new-builds", action="store_true", help="Explicitly allow local rebuilds")
    p.add_argument("--audit", action="store_true", help="Recompute the report without rerendering")
    for label in BINARIES:
        p.add_argument("--" + label, type=Path)
    a = p.parse_args()
    paths = {label: getattr(a, label) or a.root / info[0] for label, info in BINARIES.items()}
    for name, path in paths.items():
        if ledger.digest(path) != BINARIES[name][1] and not a.new_builds:
            p.error(f"Unexpected {name} library")
    if not a.audit:
        a.folder.mkdir(parents=True)
        for name, dll in paths.items():
            ledger.write_new(a.folder / (name + ".json"), prefix.run(dll))
    out = audit(a.folder, paths)
    report = a.folder / "summary.json"
    if a.audit:
        stored = json.loads(report.read_bytes())
        if any(stored[k] != out[k] for k in out if k != "host"):
            raise ValueError("Summary mismatch")
    else:
        ledger.write_new(report, out)
    print({k: (len(r["changed"]), len(r["early"])) for k, r in out["records"].items()})
    print({k: {m: len(v) for m, v in rows.items()} for k, rows in out["different"].items()})


if __name__ == "__main__":
    main()
