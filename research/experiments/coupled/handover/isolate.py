"""Read both state coordinates exactly once at the single-precision boundary."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from research.framework import observation, variant
from research.framework import provenance as ledger

from ..precision import capture, repeat

PLAN = ledger.ROOT / "docs/rd07/handover-plan.md"
NAMES = ("H1", "H3")
KINDS = ("static", "restrike")


def instrument(text):
    def edit(old, new):
        nonlocal text
        text = variant.Edit("probe.cpp", old, new).apply(text)

    edit(
        "using namespace piano::physics;",
        """using namespace piano::physics;
std::ofstream switching;
int serial = 0;
void save(double d) {
    static_assert(sizeof(double) == 8);
    switching.write(reinterpret_cast<const char *>(&d), sizeof(d));
}""",
    )
    edit(
        "    std::vector<Mode> modes;",
        """    std::vector<Mode> modes;
    void dump(const Key &k, int frame, double initial) const {
        save(serial);
        save(frame);
        save(initial);
        save(static_cast<double>(modes.size()));
        for (const auto &m : modes) {
            const int j = m.channel;
            const auto &part = k.mechanical[m.group*lanes+m.lane];
            const auto &a = j < 3 ? part.normal[j] : j == 3 ? part.side : k.auxiliary;
            save(a.x);
            save(a.v);
            save(m.mass);
            save(m.p);
        }
    }""",
    )
    line = "            const auto low = observe.getState(k, true);"
    edit(line, "            observe.dump(k,i,e0);\n" + line)
    edit("    table << '\\n';\n}\n}", "    table << '\\n';\n    ++serial;\n}\n}")
    edit("if (argc != 3)", "if (argc != 4)")
    line = "    std::ofstream table(argv[1]), raw(argv[2], std::ios::binary);"
    edit(line, line + "\n    switching.open(argv[3], std::ios::binary);")
    edit("return table && raw ? 0 : 1;", "switching.close();\n    return table && raw && switching ? 0 : 1;")
    return text


def project(root, target, kind, name):
    if name not in NAMES or kind not in KINDS:
        raise ValueError((name, kind))
    prior = (
        capture.project(root / "engines", root / "probes", name)
        if kind == "static"
        else repeat.project(root, name)
    )
    observed = observation.verify(*prior)
    folder, original, deps, sources, stimulus, _, outputs = prior
    sources["probe.cpp"] = instrument(sources["probe.cpp"].decode("utf8")).encode("utf8")
    deps.extend([__file__, PLAN, original / "finish.json"])
    for w in capture.WIDTHS:
        outputs["probe_" + w].append(w + ".switch")
    return (
        folder,
        target / kind / name,
        deps,
        sources,
        stimulus,
        "R38g-" + kind + "-" + name,
        outputs,
    ), observed


def check(spec, previous):
    answer = observation.verify(*spec)
    for program, data in previous["result"]["outputs"].items():
        artifacts = answer["result"]["outputs"][program]["files"]
        for suffix, digest in data["files"].items():
            if artifacts[suffix] != digest:
                raise ValueError(("Observer affected original results", program, suffix))
    return answer


def verify(root, target, kind, name):
    return check(*project(root, target, kind, name))


def run(root, target, kind, name, jobs):
    spec, previous = project(root, target, kind, name)
    observation.run(*spec, jobs)
    return name, check(spec, previous)["result"]["elapsed"]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("target", type=Path)
    p.add_argument("kind", choices=KINDS)
    p.add_argument("--jobs", type=int, default=2, choices=range(1, 7))
    a = p.parse_args()
    with ThreadPoolExecutor(2) as pool:
        for pair in pool.map(lambda n: run(a.root, a.target, a.kind, n, a.jobs), NAMES):
            print(*pair, flush=True)
