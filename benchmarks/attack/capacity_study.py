"""Paired release build, acquisition and replay for the unchanged A03 workloads.

Keep each study's selection of source revisions, randomization and decision rules
separate. A logged first run and any confirmation use disjoint output directories.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import capacity_effects as effects
import capacity_pairs as cap

q, require = cap.q, cap.require
ROOT = q.ROOT
SIZES = {"cold": 96, "short": 20, "long": 4}
WIDTHS = ("sse2", "avx2")


@dataclass(frozen=True)
class Study:
    code: str
    files: tuple[Path, ...]
    contract: Callable[[str], dict]
    seeds: dict[str, int]

    def hashes(self):
        paths = (
            *self.files,
            Path(__file__).resolve(),
            Path(effects.__file__),
            Path(effects.locations.__file__),
            q.build.HERE / "build.py",
        )
        return {p.relative_to(ROOT).as_posix(): q.build.digest(p) for p in paths}

    def spec(self, batch, confirm=False):
        require(
            set(self.seeds) == set(SIZES) and len({s + i for s in self.seeds.values() for i in (0, 100)}) == 6,
            "Missing or reused study seed",
        )
        return cap.evidence(batch, self.seeds[batch] + (100 if confirm else 0), SIZES[batch], WIDTHS)


def build(study, path, commit):
    label = path.name
    require(re.fullmatch("[a-z][a-z0-9_-]{0,22}", label), "Use a short, new study name")
    details = study.contract(commit)
    prefix = study.code.lower() + "-" + label + "-"
    folders = {cap.BASE: prefix + "base", cap.OTHER: prefix + "other"}
    require(not any((q.build.WORK / tag).exists() for tag in folders.values()), "Used build name")
    revisions = {cap.BASE: details["base"], cap.OTHER: details["revision"]}
    path.mkdir(parents=True)
    plan = {
        "id": study.code,
        "sources": details,
        "revisions": revisions,
        "labels": folders,
        "started": q.now(),
        "scripts": study.hashes(),
        "shared": cap.script_ids(),
    }
    q.save(path / "prepare.json", plan)
    for k, folder in folders.items():
        with (path / (k + ".log")).open("xb") as log:
            subprocess.run(
                [sys.executable, "-B", "-X", "utf8", q.build.HERE / "build.py", revisions[k], folder],
                check=True,
                cwd=ROOT,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
        print(k, folder, flush=True)
    _, manifests = cap.linked_programs(folders, revisions)
    q.save(
        path / "inputs.json",
        {"plan": q.build.digest(path / "prepare.json"), "binaries": manifests, "ended": q.now()},
    )


def check(study, path):
    plan = cap.read(path / "prepare.json")
    saved = cap.read(path / "inputs.json")
    require(
        saved["plan"] == q.build.digest(path / "prepare.json")
        and plan["id"] == study.code
        and plan["scripts"] == study.hashes()
        and cap.script_ids() == plan["shared"],
        "Build check or recording tools changed",
    )
    bound = study.contract(plan["revisions"][cap.OTHER])
    require(bound == plan["sources"] and plan["revisions"][cap.BASE] == bound["base"], "Changed candidate")
    bins, manifests = cap.linked_programs(plan["labels"], plan["revisions"])
    require(manifests == saved["binaries"], "Release manifests changed")
    return {"source": plan, "lock": q.build.digest(path / "inputs.json")}, bins, manifests


def run(study, opts):
    path = opts.root
    if opts.action == "build":
        build(study, path, opts.commit)
    if opts.action in ("build", "check"):
        print(check(study, path)[0]["lock"])
        return
    design = study.spec(opts.batch, opts.confirm)
    dest = path / (opts.batch + ("-confirm" if opts.confirm else ""))
    if opts.action == "record":
        require(opts.exclusive, "Dedicated measurement required")
        if opts.confirm:
            require((path / opts.batch / "summary.json").is_file(), "Require the first result")
        cap.record(dest, design, lambda: check(study, path))
        return
    summary = effects.summarize(cap.paired_samples(dest, design, lambda: check(study, path)))
    start = cap.read(dest / "plan.json")
    start["design"].pop("jobs")
    result = dict(id=study.code, plan=start, done=cap.read(dest / "done.json"), **summary)
    out = dest / "summary.json"
    if opts.action == "replay":
        q.save(out, result)
    require(result == cap.read(out), "Different summary")
    for row in summary["cases"]:
        print(row["name"], row["backend"], row["other"], row["review"], row["historical"]["misses"])
    print(q.build.digest(out))


def main(study, description):
    require(re.fullmatch("[AR][0-9]+[a-z]*", study.code), "Invalid study identifier")
    p = argparse.ArgumentParser(description=description)
    sub = p.add_subparsers(dest="action", required=True)
    for mode in ("build", "check", "record", "replay", "verify"):
        t = sub.add_parser(mode)
        t.add_argument("root", type=Path)
        if mode == "build":
            t.add_argument("commit")
        if mode in ("record", "replay", "verify"):
            t.add_argument("batch", choices=SIZES)
            t.add_argument("--confirm", action="store_true")
        if mode == "record":
            t.add_argument("--exclusive", action="store_true", required=True)
    run(study, p.parse_args())
