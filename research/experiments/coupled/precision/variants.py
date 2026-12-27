"""R38e. Separate precision choices under one law, preserving R38c as an immutable reference."""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant

from ..instrument import variants as old

HERE = Path(__file__).resolve().parent
SOURCE, PATH = old.SOURCE, old.PATH
PLAN = ledger.ROOT / "docs/rd07/precision-plan.md"
PRECISION = {"D": "full", "M": "step", "F": "force", "H": "release"}
MODELS = tuple(prefix + law for prefix in PRECISION for law in ("1", "3"))


def text(name):
    return (HERE / name).read_text(encoding="utf8").rstrip()


def edits(name):
    if name not in MODELS:
        raise ValueError("Unknown method")
    before = variant.git("show", f"{SOURCE}:engine/{PATH}").decode("utf8")
    changes = []

    def edit(old_text, new_text):
        changes.append(variant.Edit(PATH, old_text, new_text))

    def span(start, end, replacement, anchor=""):
        i = before.index(start, before.index(anchor))
        j = before.index(end, i)
        edit(before[i:j], replacement + "\n" if replacement else "")

    scheme = text("rotation.inc").replace("R38_MODE", PRECISION[name[0]])
    scheme = scheme.replace("R38_HISTORY", str(name[1] == "3").lower())
    first = '#include "physics/strings.h"'
    edit(first, first + "\n" + old.material_source())
    edit("struct Key {", scheme + "\nstruct Key {")
    edit(
        "        fullCompliance = compliance;", "        fullCompliance = compliance;\n        initTransport();"
    )
    edit("        contact = life = 0;", "        contact = life = 0;\n        precise = false;")
    edit("            life = 0;\n", "            life = 0;\n            precise = false;\n")
    edit(
        "        ContactSum y;\n        const auto [contactBrightness, next]",
        "        const auto [contactBrightness, next]",
    )
    span(
        "        for (int i = 0; i < count; ++i) {\n            V q = mul(g[i].x[0],",
        "        retreat = 0;",
        "",
    )
    edit("        // The first non-zero force", "        setTransport();\n        // The first non-zero force")
    span("    // Eliminate the linear string modes", "    // Extra amplitude loss", text("mechanics.inc"))
    edit(
        "        const float push = impact ? hammer<S, uniform>() : 0.f;",
        "        const double applied = prepare<S,impact>(damper);\n        const float push = float(applied);",
    )
    edit("        ContactSum y;\n        V freeDecay", "        double position = 0.;\n        V freeDecay")
    edit("            V nx[S], nv[S];\n            V impulse", "            V impulse")
    span(
        "            for (int j = 0; j < S; ++j) {\n                V x = z.x[j], v = z.v[j];",
        "            if (i < axial.groups)",
        text("advance.inc"),
        "    ATELIER_FORCE_INLINE float step(",
    )
    span(
        "        if (bPickup != 0) {",
        "        across = sum(lateral)",
        text("secondary.inc"),
        "        float separate = 0;",
    )
    edit(
        "            compression = xh - sum(y) - bShape * bx;",
        """            gap38 = strikeX - position;
            compression = float(gap38);
            material.store(1000 * gap38);""",
    )
    return changes


def design(name):
    return {
        "id": "R38e",
        "source": SOURCE,
        "instrument": name,
        "mode": PRECISION[name[0]],
        "reference": "A" + name[1],
        "plan": ledger.digest(PLAN),
        "script": ledger.digest(__file__),
        "original": ledger.digest(old.__file__),
    }


def verify(folder, name):
    path = folder / name
    stamp = variant.identity(path)
    if (
        json.loads((path / "design.json").read_bytes()) != design(name)
        or stamp["source"]["commit"] != SOURCE
        or stamp["changes"] != list(map(asdict, edits(name)))
    ):
        raise ValueError("Changed experimental engine")
    return variant.verify(path)


def build(folder, name, jobs):
    metadata = design(name)
    variant.build(folder / name, SOURCE, edits(name), jobs=jobs)
    if design(name) != metadata:
        raise ValueError("Changed experiment")
    ledger.write_new(folder / name / "design.json", metadata)
    return name, verify(folder, name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--names", nargs="+", choices=MODELS, default=MODELS)
    p.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    p.add_argument("--parallel", type=int, default=2, choices=range(1, 5))
    a = p.parse_args()
    with ThreadPoolExecutor(a.parallel) as pool:
        for name, path in pool.map(lambda k: build(a.folder, k, a.jobs), a.names):
            print(name, path, flush=True)
