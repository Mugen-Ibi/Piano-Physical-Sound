"""R39r. Use the frozen linked harness in a distinct process with a second order."""
import argparse
import json
from pathlib import Path

import linked as q
from report_linked import batch

ORDER = dict(short=3943, long=3947)
DESIGN = q.ROOT / "docs/rd07/sse-repeat-plan.md"


def reference(root, tag):
    done = json.loads((root/"done.json").read_bytes())
    plan = json.loads((root/"plan.json").read_bytes())
    q.require(done["files"] == q.confirm.checksums(root) and plan["scripts"] == q.harness()
              and plan["test"] == tag and plan["seed"] == q.SEEDS[tag]
              and plan["jobs"] == list(q.jobs(tag)) and plan["input"] == q.inputs(tag), "Invalid reference")
    return plan


def replay_signals(root):
    records = {}
    with (root/"runs.jsonl").open(encoding="utf8") as stream:
        plan = json.loads((root/"plan.json").read_bytes())
        for i, job in enumerate(plan["jobs"]):
            for label in job["order"]:
                r = json.loads(next(stream))
                mark = job["case"], job["backend"]
                q.require(r["index"] == i and r["label"] == label
                          and records.setdefault(mark, r["pcm"]) == r["pcm"], "Inconsistent audio")
        q.require(next(stream, None) is None, "Extra trials")
    return records


def repeat(tag, original, dest, out=None):
    first = reference(original, tag)
    old_signals = replay_signals(original)
    source, old = q.harness, q.SEEDS
    # Keep the original code and settings immutable on disk. The recorder
    # invokes the extra integrity checks at start, finish and each replay.
    def audit():
        return {**source(), "repeat": q.build.digest(Path(__file__)), "protocol": q.build.digest(DESIGN),
                "original": q.build.digest(original/"done.json")}
    try:
        q.SEEDS = {**old, tag: ORDER[tag]}
        q.harness = audit
        q.require(list(q.jobs(tag)) != first["jobs"], "Original order")
        if out is None:
            q.require(q.binaries()[1] == first["builds"], "Rebuilt or changed before retest")
            q.record(dest, tag)
        else:
            summary = batch(dest, tag)
            q.require(summary["plan"]["builds"] == first["builds"], "Different release")
        q.require(replay_signals(dest) == old_signals, "Output differs across orders")
    finally:
        q.harness, q.SEEDS = source, old
    q.require(first == reference(original, tag), "Changed reference")
    if out is not None:
        q.save(out, summary)
        print(summary["launches"], summary["calls"], summary["comparison"])


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("batch", choices=ORDER)
    p.add_argument("original", type=Path)
    p.add_argument("dest", type=Path)
    action = p.add_mutually_exclusive_group(required=True)
    action.add_argument("--out", type=Path, help="Replay already captured measurements")
    action.add_argument("--exclusive", action="store_true", help="Record a new, isolated batch")
    a = p.parse_args()
    repeat(a.batch, a.original, a.dest, a.out)
