"""R41d. Same contact equation, different lifetime of the point prediction."""

import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "precision"))
import check as prior

ledger, variant, r41 = prior.ledger, prior.variant, prior.r41
require = r41.require
BASE = prior.SRC
PLAN = ledger.ROOT / "docs/rd07/first-step-abi-plan.md"
CANDIDATES = ("first", "predict", "refresh", "local")
POSITIVE = "both"
MODELS = ("base", *CANDIDATES, POSITIVE)
WIRE = prior.WIRE
CONTACT = r41.CONTACT


def changes(name):
    require(name in MODELS, "Unknown contact model")
    if name in ("base", "first", POSITIVE):
        return r41.edits(name)
    # Reuse just the checked R41b algorithm. The last three edits inject trace
    # and setter hooks into the instrumented build. None may appear here.
    checked = prior.changes("refresh")
    require(
        [e.before for e in checked[-3:]]
        == [
            "namespace piano::physics {",
            "        const float pressure = launchPressure(velocity);",
            "        const float force = solveContact(input);",
        ],
        "Instrumentation boundary changed",
    )
    edits = checked[:-3]
    if name == "refresh":
        return edits
    if name == "predict":
        require(sum(e.path == CONTACT for e in edits) == 1, "Expected first evaluation edit")
        return [e for e in edits if e.path != CONTACT]

    # Give the projection exactly the lifetime of the render loop. Remove
    # the member and put the initial prediction in the receiving stack frame.
    seed = edits.pop()
    require(seed.before.startswith("        // With continuous full clearance"), "Prediction anchor")
    initial = seed.after.removesuffix(seed.before)
    require(edits[0].before == "    float pendingAxial{};", "State anchor")
    edits.pop(0)

    def edit(before, after):
        edits.append(variant.Edit(WIRE, before, after))

    marker = "        const bool supported = damperState->raised();"
    edit(marker, "        float predictedNext = 0;\n" + initial + marker)
    edit("    float hammer() {", "    float hammer(float predictedNext) {")
    edit(
        "float step(float damper, float &load, float &upper)",
        "float step(float damper, float &load, float &upper, float &predictedNext)",
    )
    edit("hammer<S, uniform>()", "hammer<S, uniform>(predictedNext)")
    original = variant.git("show", BASE + ":engine/" + WIRE).decode()
    tail = "field.upper[i])"
    uses = [line for line in original.splitlines() if tail in line and "step<" in line]
    require(len(uses) == 5, "Unexpected impact or free path")
    for line in uses:
        edit(line, line.replace(tail, "field.upper[i], predictedNext)"))
    return edits


def scripts():
    paths = [
        Path(__file__),
        PLAN,
        Path(prior.__file__),
        Path(r41.__file__),
        Path(variant.__file__),
        r41.HERE / "first.inc",
        r41.HERE / "carry.inc",
        Path(ledger.__file__),
    ]
    return {p.relative_to(ledger.ROOT).as_posix(): ledger.digest(p) for p in paths}


def expected(name, original):
    edits = changes(name)
    after = original.copy()
    for item in edits:
        require(item.path in (CONTACT, WIRE), "Unexpected path")
        after[item.path] = item.apply(after[item.path])
    require(not any("fpObserve" in s or "fpSeed" in s for s in after.values()), "Instrumentation escaped")
    require((after[CONTACT] == original[CONTACT]) == (name in ("base", "predict")), "First scope")
    require((after[WIRE] == original[WIRE]) == (name in ("base", "first")), "Projection scope")
    return after


def read(folder):
    items = {}
    original = {p: variant.git("show", BASE + ":engine/" + p).decode() for p in (CONTACT, WIRE)}
    for name in MODELS:
        root = folder / name
        engine = root / "source/engine"
        stamp = variant.identity(root)
        library = variant.verify(root)
        require(
            stamp["source"]["commit"] == BASE and stamp["changes"] == list(map(asdict, changes(name))),
            "Changed edits in " + name,
        )
        tree = variant.files(engine)
        after = expected(name, original)
        if name == "base":
            control = tree
            compiler = ledger.build_identity(library)["observed_cmake"]
        check = control | {path: sha256(data.encode()).hexdigest() for path, data in after.items()}
        require(
            check == tree and ledger.build_identity(library)["observed_cmake"] == compiler,
            "Different engine files or build settings in " + name,
        )
        items[name] = {
            "patch": stamp["patch_sha256"],
            "binary": ledger.digest(library),
            "manifest": stamp["finish_sha256"],
        }
    return {"source": BASE, "compiler": compiler, "scripts": scripts(), "models": items}


def verified(folder):
    stamp = read(folder)
    require(stamp == json.loads((folder / "models.json").read_bytes()), "Changed run")
    return stamp, {name: variant.verify(folder / name) for name in MODELS}


def build(folder, jobs, parallel):
    folder.mkdir(parents=True)
    start = scripts()
    ledger.write_new(
        folder / "plan.json",
        {
            "scripts": start,
            "host": ledger.environment(),
            "started": ledger.timestamp(),
            "jobs": jobs,
            "parallel": parallel,
        },
    )

    def make(name):
        return variant.build(folder / name, BASE, changes(name), jobs=jobs)

    with ThreadPoolExecutor(parallel) as workers:
        for path in workers.map(make, MODELS):
            print(path, flush=True)
    stamp = read(folder)
    require(start == stamp["scripts"], "Model tools changed during build")
    ledger.write_new(folder / "models.json", stamp)
    verified(folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    parser.add_argument("--parallel", type=int, choices=range(1, 4), default=2)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if not args.verify:
        build(args.folder, args.jobs, args.parallel)
    print(verified(args.folder)[0]["models"])
