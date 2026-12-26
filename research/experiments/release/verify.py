"""Compare migrated R37 estimators with the original development experiments."""
import argparse
import json
from pathlib import Path

from research.framework import provenance as ledger

HERE = Path(__file__).resolve().parent.parent
EXPECTED = {
    "release": ("rows.json", "af23a7332bb6bb1c54eb00fc00a4d8c7d7879cfe057871fa2c4a1d05ebbdd174"),
    "key_return": ("rows.jsonl", "123f324a488fc5c2c448b888533c359b3b7497ef8332ec37427b7239d9076615"),
    "release_paths": ("rows.jsonl", "8e6dc9936055e9d1a8db0f3a742a4966993cb3a4200ad3b7b5b66ef5462b65f3"),
    "velocity": ("rows.jsonl", "a4274832e1ac042a3625f775d3f070663b0327daf01a6b3d79c00df65e8d21c6"),
}


def normalized(group, summary):
    """Omit only DLL, build, and script capture identities from the numerical comparison."""
    if group == "key_return":
        summary.pop("freeze")
        for name in "BWF":
            summary["hashes"].pop(name)
    elif group == "release_paths":
        summary.pop("frozen")
        summary.pop("probes")
    elif group == "velocity":
        summary.pop("frozen")
        summary["identity"].pop("finish_sha256")
    return summary


def verify(group, directory):
    filename, expected = EXPECTED[group]
    row_file = directory / filename
    if ledger.digest(row_file) != expected:
        raise ValueError(f"Different per-example records: {group}")
    size = len(json.loads(row_file.read_bytes()) if filename.endswith(".json") else row_file.read_bytes().splitlines())
    if size != (970 if group == "velocity" else 208):
        raise ValueError("Unexpected cohort size")
    source = HERE / group
    reports = ["summary.json"]
    if group == "release":
        reports.extend(["details.json", "controls.json"])
    if group == "release_paths":
        reports.append("diagnostics.json")
    if group == "velocity":
        reports.append("steps.json")
    observed = {}
    for name in reports:
        a, b = (json.loads((p/name).read_bytes()) for p in (source, directory))
        if name == "summary.json":
            a, b = normalized(group, a), normalized(group, b)
        if a != b:
            raise ValueError(f"Different numerical results: {group} {name}")
        observed[name] = ledger.digest(directory / name)
    sources = {p.name: ledger.digest(p) for p in sorted(source.glob("*.py"))}
    sources["release/common.py"] = ledger.digest(HERE / "release/common.py")
    return dict(rows=size, sha256=expected, summaries=observed, sources=sources)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for group in EXPECTED:
        parser.add_argument(group, type=Path)
    parser.add_argument("destination", type=Path)
    opts = parser.parse_args()
    ledger.write_new(opts.destination, {k: verify(k, getattr(opts, k)) for k in EXPECTED})
