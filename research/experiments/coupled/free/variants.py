"""R38k. Hold the R38e contact, return and radiation paths constant."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant

from ..precision import variants as old

HERE = Path(__file__).resolve().parent
PLAN = ledger.ROOT / "docs/rd07/precision-tail-plan.md"
SOURCE = old.SOURCE
PARENTS = {"L1": "D1", "V1": "D1", "V3": "D3"}


def body(name):
    return (HERE / (name + ".inc")).read_text(encoding="utf8").rstrip()


def edits(name):
    base = PARENTS[name]
    changes = old.edits(base)
    packed = name.startswith("V")
    scalar = body("scalar")
    adjust = scalar
    if packed:
        adjust = scalar[: scalar.index("    static Pair rotate")] + body("vector")

    def edit(a, b):
        changes.append(variant.Edit(old.PATH, a, b))

    if packed:
        end = "} // namespace transport\nstruct Key {"
        edit(end, "} // namespace transport\n" + body("lanes") + "\nstruct Key {")
        edit("    void setTransport() {", "    void setTransport() {\n        restore();")
    anchor = "    // Extra amplitude loss from the hammer can outlast the contact even"
    edit(anchor, adjust + "\n" + anchor)
    edit(
        "const double applied = prepare<S,impact>(damper);",
        "const double applied = impact ? prepare<S,true>(damper) : 0.;",
    )
    edit(
        old.text("advance.inc"),
        """            V h = zero(), hv = zero();
            if constexpr (impact)
                updatePrecise<S>(i, applied, position, tx, tv, h, hv);
            else
                freeStep<S>(i, 1 - (damper - pedalLoss), tx, tv, h, hv);""",
    )
    auxiliary = """        if (bShape != 0) {
            if constexpr (!impact) {
                transport::Estimate unused;
                auxiliary.predict(1.);
                auxiliary.response(unused, 1 - ((damper - pedalLoss) + slideLoss));
            }
            double x = 0., v = 0.;
            auxiliary.move(applied, position, x, v);
            bx = float(auxiliary.x);
            bv = float(auxiliary.v);
            separate = float(x) * bPickup;
        }"""
    if packed:
        auxiliary = "        if constexpr (!impact) freeActive = true;\n" + auxiliary
    edit(old.text("secondary.inc"), auxiliary)
    # D1 declares these local terms for the old M/H branch.
    edit("        constexpr bool open = loss == Loss::none;\n", "")
    edit("        constexpr bool lifted = loss != Loss::general;\n", "")
    edit("        V freeDecay = splat(1 - (damper - pedalLoss));\n", "")
    return changes


def design(name):
    return {
        "id": "R38k",
        "model": name,
        "reference": PARENTS[name],
        "commit": SOURCE,
        "plan": ledger.digest(PLAN),
        "version": ledger.digest(__file__),
        "parent": old.design(PARENTS[name]),
        "files": {f.name: ledger.digest(f) for f in HERE.glob("*.inc")},
    }


def verify(folder, name):
    if name in PARENTS.values():
        return old.verify(folder, name)
    folder = folder / name
    stamp = variant.identity(folder)
    if (
        stamp["source"]["commit"] != SOURCE
        or stamp["changes"] != list(map(asdict, edits(name)))
        or design(name) != json.loads((folder / "design.json").read_bytes())
    ):
        raise ValueError("Changed R38k design")
    return variant.verify(folder)


def build(folder, name, jobs):
    meta = design(name)
    variant.build(folder / name, SOURCE, edits(name), jobs=jobs)
    if design(name) != meta:
        raise ValueError("Changed protocol during build")
    ledger.write_new(folder / name / "design.json", meta)
    return verify(folder, name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--names", choices=tuple(PARENTS), nargs="+", default=tuple(PARENTS))
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    p.add_argument("--parallel", type=int, choices=range(1, 4), default=2)
    a = p.parse_args()
    if len(a.names) != len(set(a.names)):
        p.error("Each trial requires a fresh name")
    with ThreadPoolExecutor(a.parallel) as pool:
        for path in pool.map(lambda k: build(a.folder, k, a.jobs), a.names):
            print(path, flush=True)
