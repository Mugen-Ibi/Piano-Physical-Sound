"""Replay the timing reduction from the retained per-callback samples; no synthesis."""
import argparse
import hashlib
import json
from pathlib import Path
import struct

from build import digest
from cases import Case, events
from run import encode
from stats import EMPTY, RUN, paired, summarize


def verify(folder):
    record = json.loads((folder / "capacity.json").read_bytes())
    path = folder / "samples.bin"
    if digest(path) != record["trace_sha256"]:
        raise ValueError("Trace checksum mismatch")
    total = 0
    with path.open("rb") as f:
        for row in record["profiles"]:
            case = Case(*row["case"])
            data = {k: [] for k in record["builds"]}
            if f.tell() != row["trace_offset"] or len(row["order"]) != record["repeats"]:
                raise ValueError(f"Bad sequence or offset: {case}")
            for i, order in enumerate(row["order"]):
                if sorted(order) != sorted(data):
                    raise ValueError(f"Unpaired trial: {case}")
                for name in order:
                    stats = row["results"][name]
                    meta = dict(zip(RUN, stats["trials"][i], strict=True))
                    meta.update(hz=stats["hz"], msvc=stats["msvc"])
                    for k in ("before", "ready", "done", "construction", "playback", "destruction"):
                        meta[k] = stats[k][i]
                    raw = f.read(16 * case.blocks)
                    if len(raw) != 16 * case.blocks:
                        raise ValueError("Truncated trace")
                    if record["version"] == 2:
                        if record["empty_calls_per_trial"] != EMPTY:
                            raise ValueError("Wrong timer sample count")
                        meta["empty"] = list(struct.iter_unpack("<QQ", f.read(16 * EMPTY)))
                    data[name].append((meta, list(struct.iter_unpack("<QQ", raw))))
                    total += case.blocks
            stream = stream_for(folder.parent / record["control"] / "echo.txt", row)
            rebuilt = {name: summarize(case, stream, values) for name, values in data.items()}
            if rebuilt != row["results"]:
                raise ValueError(f"Different timing reduction: {case}")
            for name, change in row["delta_pct"].items():
                if paired(rebuilt[record["control"]], rebuilt[name]) != change:
                    raise ValueError(f"Different matched reduction: {case}")
        if f.read(1):
            raise ValueError("Trailing data")
    print(folder.name, len(record["profiles"]), "cases,", total, "callback samples")


def stream_for(path, row):
    case = Case(*row["case"])
    echo = []
    if case.mode == "echo":
        echo = [tuple(map(int, line.split())) for line in path.read_bytes().splitlines()[1:]]
    stream = list(events(case, echo))
    if hashlib.sha256(encode(case, stream)).hexdigest() != row["input"]:
        raise ValueError(f"Different events: {case}")
    return stream


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    for path in parser.parse_args().folders:
        verify(path)
