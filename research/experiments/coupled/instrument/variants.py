"""Build the R38c full-engine test instruments from one immutable revision."""
import argparse
from pathlib import Path

from research.framework import provenance as ledger, variant

HERE = Path(__file__).resolve().parent
SOURCE = "343395634626770e59993156249754617a36f763"
PATH = "physics/strings.cpp"
MODELS = ("control", "A1", "B1", "A3", "B3")
PLAN = ledger.ROOT / "docs/rd07/coupled-engine-plan.md"


def file(name):
    return (HERE / name).read_text(encoding="utf8").rstrip()


def material_source():
    # Bundle pinned source directly in the patch, leaving the isolated engine
    # buildable after the research suite is removed.
    texts = (file("../../material/solve.h"), file("../../material/hammer.h"), file("../felt.h"))
    return "\n".join(line for text in texts for line in text.splitlines()
                     if not line.startswith(("#pragma once", '#include "')))


def edits(name):
    if name not in MODELS:
        raise ValueError(name)
    if name == "control":
        return []
    frozen = variant.git("show", f"{SOURCE}:engine/{PATH}").decode("utf8")
    changes = []

    def change(before, after):
        changes.append(variant.Edit(PATH, before, after))

    def span(start, stop, after, anchor=""):
        i = frozen.index(start, frozen.index(anchor))
        j = frozen.index(stop, i)
        change(frozen[i:j], after + "\n")

    transport = file("transport.inc").replace("R38_VELOCITY", str(name.startswith("B")).lower())
    transport = transport.replace("R38_HISTORY", str(name.endswith("3")).lower())
    head = '#include "physics/strings.h"'
    change(head, head + "\n" + material_source())
    change("struct Key {", transport + "\nstruct Key {")
    change("        fullCompliance = compliance;", "        fullCompliance = compliance;\n        initTransport();")
    change("        // The first non-zero force", "        setTransport();\n        // The first non-zero force")
    span("    // Eliminate the linear string modes", "    // Extra amplitude loss", file("contact.inc"))
    change("        constexpr bool open = loss == Loss::none;\n        constexpr bool lifted = loss != Loss::general;\n"
           "        const float push = impact ? hammer<S, uniform>() : 0.f;",
           "        const float push = impact ? collision<S>(damper) : 0.f;")
    change("            V nx[S], nv[S];\n", "")
    span("            for (int j = 0; j < S; ++j) {\n                V x = z.x[j], v = z.v[j];",
         "            if (i < axial.groups)", file("advance.inc"), "    ATELIER_FORCE_INLINE float step(")
    span("            float velocity = bv;", "        }\n        across = sum(lateral)",
         """            V x = splat(bx), v = splat(bv);
            const V d = splat(1 - ((damper - pedalLoss) + slideLoss));
            const auto aux = transport::single<false, impact>(auxiliary, x, v, d, force);
            bx = simd::get(x, 0);
            bv = simd::get(v, 0);
            separate = simd::get(aux.x, 0) * bPickup;""")
    change("            compression = xh - sum(y) - bShape * bx;",
           """            gap38 = strikeX - double(sum(y)) - double(bShape) * bx;
            compression = float(gap38);
            material.store(1000 * gap38);""")
    return changes


def build(folder, name, jobs):
    path = folder / name
    library = variant.build(path, SOURCE, edits(name), jobs=jobs)
    ledger.write_new(path / "design.json", dict(source=SOURCE, model=name,
                                               instrument=ledger.digest(library), plan=ledger.digest(PLAN)))
    return verify(folder, name)


def verify(folder, name):
    import json
    import dataclasses

    d = folder / name
    manifest = variant.identity(d)
    info = json.loads((d / "design.json").read_bytes())
    library = variant.verify(d)
    if not (manifest["source"]["commit"] == SOURCE and
            manifest["changes"] == [dataclasses.asdict(e) for e in edits(name)] and
            info == dict(source=SOURCE, model=name, instrument=ledger.digest(library), plan=ledger.digest(PLAN))):
        raise ValueError("Unexpected instrument or plan")
    return library


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--names", nargs="+", choices=MODELS, default=MODELS)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    for label in args.names:
        print(label, build(args.folder, label, args.jobs), flush=True)
