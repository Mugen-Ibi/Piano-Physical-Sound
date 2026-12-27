"""R38f. Retiring or replacing an in-flight hammer on a ringing key."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from itertools import product
from pathlib import Path

from research.framework import observation, variant
from research.framework import provenance as ledger

from .. import trial
from ..instrument import capture as old
from . import analysis, capture, observer, variants

PLAN = ledger.ROOT / "docs/rd07/precision-return-plan.md"
PAIRS = ((127, 0, 1, 0), (127, 0, 1, 1), (127, 0, 8, 0.5), (127, 0, 127, 1), (127, 1, 1, 0), (1, 1, 127, 0))
DELAYS = (50, 73, 137, 311, 2, 13)
RAILS = (100, 45, 0)


def grid():
    return [(key, *pair, ms, rail) for key, ms, rail, pair in product(trial.NOTES, DELAYS, RAILS, PAIRS)]


def stimulus():
    cases = grid()
    return (str(len(cases)) + "\n" + "".join(" ".join(map(str, x)) + "\n" for x in cases)).encode("ascii")


def source():
    code = observer.source()

    def edit(before, after):
        nonlocal code
        code = variant.Edit("probe.cpp", before, after).apply(code)

    def span(start, stop, text):
        i = code.index(start)
        j = code.index(stop, i)
        edit(code[i:j], text + "\n")

    span(
        "template<int S>\nvoid advance", "    std::vector<double> forces(frames);", variants.text("repeat.inc")
    )
    span(
        "        const float d = k.extraLoss;",
        "        const bool impact = k.contact",
        "        if (i == samples(5) && rail != 100)\n            k.damperState->held = false;",
    )
    span(
        "        switch (k.strings) {",
        "        if (k.precise != (impact || transport::fullTail))",
        "        continueBank(bank, 1, lift);",
    )
    edit(
        "    table << rate <<",
        """    table << earlyVel << ',' << earlyShift << ',' << ms << ',' << rail << ','
          << silent << ',' << tracking << ',' << oldForce << ',' << oldKinetic << ',' << oldPotential
          << ',' << H << ',' << oldPoint.energy << ',' << initialGap << ',' << switchIn << ',' << horizon << ',';
    table << rate <<""",
    )
    edit(
        'std::setprecision(17) << "rate,key,',
        'std::setprecision(17) << "v1,s1,ms,rail,silent,tracking,oldF,oldH,oldU,H,S,initGap,switch_in,horizon,rate,key,',
    )
    span("    for (int rate : {44100,", "    table.close();", variants.text("repeat_main.inc"))
    return code


def project(root, name):
    folder = root / "engines"
    variants.verify(folder, name)
    proof = root / "audit.json"
    info = json.loads(proof.read_bytes())
    if info["id"] != "R38e" or info["script"] != ledger.digest(analysis.__file__):
        raise ValueError("Check the static trial first")
    instrument = info["methods"][name]
    if instrument["native"] != capture.verify(folder, root / "probes", name) or not all(
        x["all"]["diagnostics"] for x in instrument["widths"].values()
    ):
        raise ValueError("Invalid static control")
    deps = [
        __file__,
        variants.__file__,
        observer.__file__,
        capture.__file__,
        variants.PLAN,
        PLAN,
        proof,
        variants.HERE / "repeat.inc",
        variants.HERE / "repeat_main.inc",
        trial.__file__,
        old.HERE / "probe.cpp",
        old.HERE / "CMakeLists.txt",
    ]
    files = {"probe.cpp": source().encode("utf8"), "CMakeLists.txt": (old.HERE / "CMakeLists.txt").read_bytes()}
    outputs = {"probe_" + w: [w + ".csv", w + ".f64"] for w in capture.WIDTHS}
    return folder / name, root / "repeat" / name, deps, files, stimulus(), "R38f-" + name, outputs


def verify(root, name):
    return observation.verify(*project(root, name))


def run(root, name, jobs):
    observation.run(*project(root, name), jobs)
    return name, verify(root, name)["result"]["elapsed"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--names", nargs="+", choices=variants.MODELS, default=variants.MODELS)
    p.add_argument("--jobs", type=int, choices=range(1, 7), default=2)
    p.add_argument("--parallel", type=int, choices=range(1, 5), default=2)
    a = p.parse_args()
    with ThreadPoolExecutor(a.parallel) as pool:
        for name, seconds in pool.map(lambda x: run(a.root, x, a.jobs), a.names):
            print(name, seconds, flush=True)
