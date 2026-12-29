"""A12b. Compare a verified, isolated mechanism extraction to its unmodified parent."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "attack"))
import capacity_study as trial

ROOT, require, read, digest = trial.ROOT, trial.require, trial.cap.read, trial.q.build.digest
BASE = "3810c9132c875455335fa9fff13b930e68a8db35"
FILES = (
    "engine/dsp/modal.h",
    "engine/physics/returns.h",
    "engine/physics/action.h",
    "tests/components.cpp",
    "research/parameters/families.tsv",
    "research/parameters/quantities.tsv",
    "research/experiments/frame_trace.cpp",
    "research/parameters/coefficients.cpp",
    "research/parameters/inventory.py",
    "research/parameters/probe.py",
    "tests/parameter_analysis.py",
    "engine/parameters/mechanism.h",
)
PROOF = ROOT / "research/measurements/architecture/frame12"
SCRIPTS = (
    Path(__file__).resolve(),
    HERE / "compare.py",
    HERE / "CMakeLists.txt",
    HERE / "probe.cpp",
    ROOT / "docs/architecture/frame-plan.md",
    ROOT / "docs/architecture/frame-performance-plan.md",
)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf8").strip()


def identity(tag, commits, trees):
    folder = PROOF / tag
    start, proof, finish = [folder / (key + ".json") for key in ("start", "proof", "finish")]
    info = read(start)
    result = read(proof)
    require(
        read(finish)["proof"] == digest(proof)
        and result["start"] == digest(start)
        and result["equal"]
        and not result["changed"]
        and result["first_word"] is None,
        f"{tag} proof changed",
    )
    for name, rev, tree in zip(("before", "after"), commits, trees, strict=True):
        item = info["materials"][name]
        require(item["commit"] == rev and item["engine_tree"] == tree, "Unmatched mechanism inputs")
    before = result["trials"]["before"]
    after = result["trials"]["after"]
    require(
        before["trace"] == after["trace"]
        and before["words"] == after["words"] > 0
        and before["fields"] == after["fields"]
        and [r["rate"] for r in before["fields"]] == [44100, 48000, 88200, 96000],
        "Mismatched waveform",
    )
    return {p.name: digest(p) for p in (start, proof, finish)}


def contract(ref):
    rev = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}")
    line = git("rev-list", "--parents", "-n", "1", rev).split()
    require(len(line) == 2 and line[0] == rev, "Require a single isolated source change")
    parent = line[1]
    tree = git("rev-parse", rev + ":engine")
    require(git("rev-parse", parent + ":engine") == BASE and tree != BASE, "Unexpected engine tree")
    changes = git("diff", "--no-renames", "--name-status", parent, rev).splitlines()
    require(
        sorted(changes)
        == sorted(("A" if p == "engine/parameters/mechanism.h" else "M") + "\t" + p for p in FILES),
        "Unexpected source change",
    )
    pinned = git("rev-parse", "3433956^{commit}")
    proofs = {tag: identity(tag, (pinned, rev), (BASE, tree)) for tag in ("windows", "linux")}
    return {"base": parent, "revision": rev, "trees": [BASE, tree], "proofs": proofs}


STUDY = trial.Study("A12b", SCRIPTS, contract, {"cold": 12111, "short": 12113, "long": 12115})

if __name__ == "__main__":
    trial.main(STUDY, __doc__)
