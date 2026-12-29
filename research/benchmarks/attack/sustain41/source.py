"""Match an isolated candidate tree to R41d and R41e before linking a full-engine test."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "contract"))
import models

require, ledger, variant = models.require, models.ledger, models.variant
ROOT = ledger.ROOT
SOURCE = "343395634626770e59993156249754617a36f763"
TARGET = "local"
FILES = (models.WIRE, models.CONTACT)
EVIDENCE = {
    "first-step-abi-win": "bb9d6301ee8f97ddbdc93c1aa9f6c9fc80e4ffc40d1a59b0dea285137dcd094c",
    "first-step-abi-linux": "7467b2636609b0c655da97ee6bc070ef3ec62d3be6e301e5b8c2552320a1c135",
    "first-step-cost": "e049d750b01846778c832ddb3dcb275686be78863afd0f216507089971716c07",
}


def selected():
    require(models.BASE == SOURCE, "Model parent changed")
    reports = {}
    for tag, stamp in EVIDENCE.items():
        record = ROOT / "research/measurements/rd07" / (tag + ".json")
        require(stamp == ledger.digest(record), "Evidence changed")
        reports[tag] = json.loads(record.read_bytes())
    require(reports["first-step-cost"]["arms"][TARGET]["screen"], "Not selected")
    original = {k: variant.git("show", SOURCE + ":engine/" + k).decode() for k in FILES}
    output = models.expected(TARGET, original)
    for host in ("win", "linux"):
        report = reports["first-step-abi-" + host]
        design = report["start"]["inputs"]["models"]
        require(
            not report["holds"][TARGET]
            and report["source"] == SOURCE
            and design["scripts"] == models.scripts(),
            "R41d design differs",
        )
        require(
            design["models"][TARGET]["patch"] == patch_hash(original, output), "Source differences from R41d"
        )
    return original, output


def patch_hash(original, output):
    from difflib import unified_diff

    diff = "".join(
        "".join(
            unified_diff(
                original[p].splitlines(True),
                output[p].splitlines(True),
                fromfile="a/engine/" + p,
                tofile="b/engine/" + p,
            )
        )
        for p in sorted(FILES)
    )
    return sha256(diff.encode()).hexdigest()


def stage(folder):
    """Apply once, only to an explicitly created clean 3433956 linked worktree."""
    folder = folder.resolve(strict=True)
    require(folder != ROOT and (folder / ".git").is_file(), "Use a linked worktree")

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=folder).decode().strip()

    require(
        git("rev-parse", "HEAD") == SOURCE and not git("status", "--porcelain"),
        "Expected a clean worktree at the parent",
    )
    require(
        git("rev-parse", "--absolute-git-dir")
        .replace("\\", "/")
        .startswith((ROOT / ".git/worktrees").as_posix() + "/"),
        "Worktree belongs to another repository",
    )
    original, output = selected()
    paths = {p: folder / "engine" / p for p in FILES}
    require(
        all(
            path.is_file()
            and path.resolve().is_relative_to(folder / "engine")
            and path.read_bytes() == original[p].encode()
            for p, path in paths.items()
        ),
        "Source changed",
    )
    for p, path in paths.items():
        path.write_bytes(output[p].encode())
    print(patch_hash(original, output))


def verify(commit):
    revision = variant.git("rev-parse", "--verify", "--end-of-options", commit + "^{commit}").decode().strip()
    require(
        variant.git("rev-list", "--parents", "-n", "1", revision).decode().strip() == revision + " " + SOURCE,
        "Not a direct child of the parent",
    )
    paths = {"engine/" + p for p in FILES}
    changed = variant.git("diff", "--no-renames", "--name-status", SOURCE, revision).decode().splitlines()
    require(sorted(changed) == sorted("M\t" + p for p in paths), "Unexpected changed paths")
    original, output = selected()
    for p, raw in output.items():
        name = "engine/" + p
        require(
            variant.git("show", revision + ":" + name) == raw.encode()
            and variant.git("ls-tree", revision, name).startswith(b"100644 blob "),
            "Candidate source mismatch",
        )
    return {
        "revision": revision,
        "base": SOURCE,
        "target": TARGET,
        "patch": patch_hash(original, output),
        "files": {p: sha256(x.encode()).hexdigest() for p, x in output.items()},
        "receipts": EVIDENCE,
        "generator": models.scripts(),
        "verifier": ledger.digest(__file__),
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="mode", required=True)
    sub.add_parser("check")
    sub.add_parser("stage").add_argument("worktree", type=Path)
    sub.add_parser("verify").add_argument("commit")
    a = p.parse_args()
    if a.mode == "stage":
        stage(a.worktree)
    elif a.mode == "check":
        print(patch_hash(*selected()))
    else:
        print(json.dumps(verify(a.commit), sort_keys=True))
