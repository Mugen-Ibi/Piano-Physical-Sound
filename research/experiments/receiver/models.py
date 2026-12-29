"""A10f/g. Reuse the verified A10d delta on a clean R39q archive."""

import argparse
import zipfile
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

from research.framework import provenance as ledger
from research.framework import variant
from research.framework.variant import Edit

REVISION = "9508a84c37f7f6d518bffc552e02bc65a8e7d9af"
MODEL = "piano.cpp"
BANK = "physics/receivers.h"
DIRECT = "4c1e49301bcb8726032160eb6fd41882a3b668bfe8913f978661254fa56d8dae"
PRIMARY = ("base", "low", "direct24", "direct36", "off")
IDLE = {"rest": "base", "clock": "direct36"}


def direct():
    """Use each archived hunk, including unchanged context, as a unique anchor."""
    archive = ledger.ROOT / "research/benchmarks/receiver/snapshot/c1-d1-portable.zip"
    with zipfile.ZipFile(archive) as z:
        patch = z.read("d1/direct.diff")
    if sha256(patch).hexdigest() != DIRECT:
        raise ValueError("Unexpected A10d patch")
    edits = []
    for delta in patch.decode("ascii").split("--- a/engine/")[1:]:
        path, rest = delta.split("\n", 1)
        if path not in (BANK, "physics/passive.cpp", "physics/passive.h"):
            raise ValueError("Unexpected A10d file")
        for hunk in rest.split("\n@@ ")[1:]:
            lines = hunk.split("\n", 1)[1].splitlines(keepends=True)
            edits.append(
                Edit(
                    path,
                    "".join(s[1:] for s in lines if s[0] != "+"),
                    "".join(s[1:] for s in lines if s[0] != "-"),
                )
            )
    return edits


def idle(fixed):
    old = """        strings->block(l, r, n, lift, bass, longBridge);
        action.returns.collect(strings->dampers, lift, n);
        auto &bridge = strings->bridge;
        receivers.block(bridge, strings->dampers, lift, n, railActive, wide, sym, symBass);"""
    new = """        auto &bridge = strings->bridge;
        if (struck) {
            strings->block(l, r, n, lift, bass, longBridge);
            receivers.block(bridge, strings->dampers, lift, n, railActive, wide, sym, symBass);
        } else {
            // Before any force input, the unforced string and receiver
            // states stay at zero. The drive buffer may predate reset().
            std::fill_n(bridge.upper.begin(), n, 0.f);
"""
    if fixed:
        new += "            receivers.phase = (receivers.phase + n) % quantum;\n"
    new += """        }
        action.returns.collect(strings->dampers, lift, n);"""
    return [
        Edit(MODEL, "    acoustics::Field field;", "    acoustics::Field field;\n    bool struck{};"),
        Edit(MODEL, "        pedals = {};", "        pedals = {};\n        struck = false;"),
        Edit(
            MODEL, "    m->action.strike(k, speed);", "    m->struck = true;\n    m->action.strike(k, speed);"
        ),
        Edit(MODEL, old, new),
    ]


def edits(name):
    if name in IDLE:
        return edits(IDLE[name]) + idle(name == "clock")
    if name == "base":
        return []
    if name == "low":
        return [Edit(BANK, "_mm_set1_ps(1.e-24f)", "_mm_set1_ps(1.e-36f)")]
    if name == "off":
        return [
            Edit(
                BANK,
                """            if (!free && !railActive && stop.remaining == 0 && bank[0].silent() && bank[1].silent())
                continue;""",
                "            (void)railActive;",
            )
        ]
    if name == "direct24":
        return direct() + [Edit("physics/passive.h", "receiverFloor = 1.e-36f", "receiverFloor = 1.e-24f")]
    if name == "direct36":
        return direct()
    raise ValueError("Unknown variant")


def verify(folder, name):
    info = variant.identity(folder / name)
    if info["source"]["commit"] != REVISION or info["changes"] != [e.__dict__ for e in edits(name)]:
        raise ValueError("Unexpected candidate")
    if name == "direct36" and info["patch_sha256"] != DIRECT:
        raise ValueError("A10d patch did not reproduce")
    return variant.verify(folder / name)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("--jobs", type=int, default=2)
    p.add_argument("--parallel", type=int, default=2)
    p.add_argument("--names", nargs="+", choices=(*PRIMARY, *IDLE), default=(*PRIMARY, *IDLE))
    a = p.parse_args()
    if min(a.jobs, a.parallel) < 1 or len(set(a.names)) != len(a.names):
        p.error("Provide positive parallelism and unique versions")

    def build(name):
        variant.build(a.folder / name, REVISION, edits(name), jobs=a.parallel)
        path = verify(a.folder, name)
        return name, ledger.digest(path)

    with ThreadPoolExecutor(max_workers=a.jobs) as pool:
        for name, digest in pool.map(build, a.names):
            print(name, digest, flush=True)


if __name__ == "__main__":
    main()
