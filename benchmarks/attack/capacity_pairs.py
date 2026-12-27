"""New paired Release comparisons on the unchanged A03 probe and R39q workloads.

The study owns its build identities, randomization and analysis. This file owns the
binary clock stream and strict correspondence between input, output and metadata.
"""

from __future__ import annotations

import json
import platform
import random
from pathlib import Path

import linked as q

BASE, OTHER, SAME = "parent", "candidate", "self"
require = q.require


def linked_programs(labels, revisions):
    require(
        set(labels) == set(revisions) == {BASE, OTHER} and len(set(labels.values())) == 2,
        "Two distinct capacity builds are required",
    )
    require(
        all(label and all(c.isalnum() or c in "-_" for c in label) for label in labels.values()),
        "Invalid A03 name",
    )
    paths = {tag: q.build.WORK / label / "bin/Release/capacity.exe" for tag, label in labels.items()}
    manifests = q.run.validate({labels[tag]: path for tag, path in paths.items()})
    meta = {}
    for tag, label in labels.items():
        info = manifests[label]
        require(
            info["revision"] == revisions[tag]
            and "patch" not in info
            and info["builder"] == q.build.digest(q.build.HERE / "build.py")
            and info["archive"] == q.build.digest(q.build.WORK / label / "source.tar"),
            "Unexpected release build",
        )
        meta[tag] = info
    paths[SAME] = paths[BASE]
    return paths, meta


def schedule(profiles, widths, count, seed):
    require(count > 0 and count % 2 == 0, "Each pair needs the opposite ordering")
    rng = random.Random(seed)
    blocks = [(case, backend, other) for case in profiles for backend in widths for other in (OTHER, SAME)] * (
        count // 2
    )
    rng.shuffle(blocks)
    jobs = []
    for case, backend, other in blocks:
        order = [BASE, other]
        rng.shuffle(order)
        for labels in (order, order[::-1]):
            jobs.append({"case": case, "backend": backend, "other": other, "order": labels})
    return jobs


def script_ids():
    return {
        **q.confirm.scripts(),
        "paired": q.build.digest(Path(__file__)),
        "linked": q.build.digest(Path(q.__file__)),
    }


def evidence(batch, seed, pairs, widths):
    profiles = q.profiles(batch)
    return {
        "batch": batch,
        "seed": seed,
        "pairs": pairs,
        "widths": list(widths),
        "cases": {k: list(v) for k, v in profiles.items()},
        "jobs": schedule(profiles, widths, pairs, seed),
        "inputs": q.inputs(batch),
        "scripts": script_ids(),
    }


def validate(meta, case, backend):
    require(
        meta["backend"] == backend
        and meta["playback"] == [0, 0, 0]
        and (meta["peak"] == 0) == (case.keys == 0)
        and meta["hz"] > 0
        and bool(meta["msvc"]),
        "Unexpected output, heap, compiler or timer",
    )


def key(tag):
    return BASE if tag == SAME else tag


def record(directory, design, configuration):
    # The callback verifies source and programs both before and after the run.
    identity, paths, builds = configuration()
    profiles = q.profiles(design["batch"])
    directory.mkdir(parents=True)
    q.save(
        directory / "plan.json",
        {
            "started": q.now(),
            "design": design,
            "identity": identity,
            "builds": builds,
            "env": {"os": platform.platform(), "python": platform.python_version()},
        },
    )
    known = {}
    timers = set()
    with (
        (directory / "samples.bin").open("xb") as f,
        (directory / "runs.jsonl").open("x", encoding="utf8", newline="\n") as logs,
    ):
        for idx, job in enumerate(design["jobs"]):
            name, backend = job["case"], job["backend"]
            case = profiles[name]
            for tag in job["order"]:
                exe = paths[tag]
                score = q.run.encode(case, q.events(name, case))
                signature = q.build.digest(exe)
                require(
                    signature == builds[key(tag)]["executable"] and q.sha(score) == design["inputs"][name],
                    "Signal or executable changed before launch",
                )
                offset = f.tell()
                meta, samples, signal = q.run.execute(exe, backend, case, score, f)
                validate(meta, case, backend)
                timers.add((meta["hz"], meta["msvc"]))
                pcm = q.sha(signal)
                require(
                    len(timers) == 1
                    and len(samples) == case.blocks
                    and len(meta.pop("empty")) == q.stats.EMPTY
                    and pcm == known.setdefault((name, backend), pcm)
                    and q.build.digest(exe) == signature,
                    "Waveform, build or measurement integrity",
                )
                del signal
                row = {
                    "pair": idx,
                    "tag": tag,
                    "offset": offset,
                    "binary": signature,
                    "score": design["inputs"][name],
                    "pcm": pcm,
                    "meta": meta,
                }
                print(json.dumps(row, allow_nan=False, separators=(",", ":")), file=logs, flush=True)
            if (idx + 1) % (2 if design["batch"] == "long" else 16) == 0 or idx + 1 == len(design["jobs"]):
                print(q.now(), idx + 1, len(design["jobs"]), flush=True)
    require(
        configuration() == (identity, paths, builds) and script_ids() == design["scripts"], "Changed during run"
    )
    q.save(directory / "done.json", {"ended": q.now(), "files": q.confirm.checksums(directory)})


def read(path):
    return json.loads(path.read_bytes())


def paired_samples(directory, design, configuration):
    start = read(directory / "plan.json")
    end = read(directory / "done.json")
    require(start["design"] == design and end["files"] == q.confirm.checksums(directory), "Record mismatch")
    identity, _, builds = configuration()
    require(start["identity"] == identity and start["builds"] == builds, "Build mismatch")
    clocks = set()
    known = {}
    profiles = q.profiles(design["batch"])
    with (
        (directory / "runs.jsonl").open(encoding="utf8") as log,
        (directory / "samples.bin").open("rb") as stream,
    ):
        for idx, job in enumerate(design["jobs"]):
            name, backend = job["case"], job["backend"]
            case = profiles[name]
            records = {}
            for tag in job["order"]:
                row = json.loads(log.readline())
                meta = row["meta"]
                validate(meta, case, backend)
                clocks.add((meta["hz"], meta["msvc"]))
                require(
                    row["pair"] == idx
                    and row["tag"] == tag
                    and row["offset"] == stream.tell()
                    and row["binary"] == builds[key(tag)]["executable"]
                    and row["score"] == design["inputs"][name]
                    and row["pcm"] == known.setdefault((name, backend), row["pcm"])
                    and len(clocks) == 1,
                    "Invalid launch",
                )
                data = q.read_samples(stream, case.blocks)
                meta["empty"] = q.read_samples(stream, q.stats.EMPTY)
                require(len(data) == case.blocks and len(meta["empty"]) == q.stats.EMPTY, "Clock shape")
                records[tag] = (meta, data)
            yield job, case, row["pcm"], records[BASE], records[job["other"]]
        require(not stream.read(1) and not log.read(1), "Unexpected trailing observations")
    require(len(known) == len(profiles) * len(design["widths"]), "Inadequate coverage")
