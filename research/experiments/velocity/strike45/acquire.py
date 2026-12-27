"""R45h. Compile the same checked R45e observer for an ordered grid of ablations."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path

import numpy as np

from research.framework import observation
from research.framework import provenance as p
from research.framework.variant import Edit

from .. import recorded_panel as panel
from ..compliance45.models import ORDER, SUITE, invariant
from ..mechanism45 import build as observer
from ..wire45 import acquire as earlier

HERE = Path(__file__).resolve().parent
WIRE = earlier.HERE
require = panel.require
DEFAULT = p.ROOT / "artifacts/rd07/wire45/e1"


def panel_inputs(root):
    rows, _, end = panel.replay(root, SUITE, invariant)
    extra = [(r["key"], r["v"]) for r in panel.cohort(rows, "maps", "bass") if r["dyn"] == "P"]
    require(
        len(extra) == len(set(extra)) == 8 and all(1 <= v <= 127 and v == int(v) for _, v in extra),
        "Wrong weak commands",
    )
    schedule = sorted(set(extra) | {(k, v) for k in earlier.KEYS for v in (12, 45, 111)})
    return rows, schedule, {"input": end, "extra": list(map(list, extra))}


def witness():
    text = (WIRE / "witness.cpp").read_text(encoding="utf8")
    loop = text[text.index("    File out;") : text.index("    out.close();")]
    for anchor, change in (
        ('#include "force.cpp"', '#include "force.cpp"\n#include <iostream>'),
        ("    File() {", "    explicit File(const char *path) {"),
        ('file.open("states.f32",', "file.open(path,"),
        (
            "    for (int n = 1; n <= count; ++n)\n        coefficients",
            """    for (float x : {key.stiffnessN, key.felt.mass, key.felt.power, key.felt.hysteresis})
        out.put(x);
    for (int n = 1; n <= count; ++n)
        coefficients""",
        ),
        ("int main() {", "int main(int argc, char **argv) {"),
        (
            loop,
            """    if (argc != 2) return 1;
    File out(argv[1]);
    int n{};
    if (!(std::cin >> n)) return 2;
    for (int i = 0; i < n; ++i) {
        int midi{}, velocity{};
        if (!(std::cin >> midi >> velocity) || midi < 21 || midi > 68 || velocity < 1 || velocity > 127)
            return 3;
        strike(out, *bank, midi, velocity);
    }
""",
        ),
    ):
        text = Edit("witness.cpp", anchor, change).apply(text)
    return text.encode()


def setup(root, name, out, schedule):
    folder = root / "engines" / name
    SUITE.inspect(root / "engines", name)
    cmake = (WIRE / "CMakeLists.txt").read_text(encoding="utf8")
    cmake = Edit("cmake", '"${CMAKE_BINARY_DIR}/source/engine"', '"${REF}"').apply(cmake)
    engine = folder / "source/engine"
    generated = {
        "CMakeLists.txt": cmake.encode(),
        "witness.cpp": witness(),
        "force.cpp": observer.force_tap(engine).encode(),
    }
    scripts = [
        Path(__file__),
        HERE / "plan.md",
        Path(observer.__file__),
        Path(earlier.__file__),
        WIRE / "witness.cpp",
        WIRE / "CMakeLists.txt",
    ]
    stimulus = (str(len(schedule)) + "\n" + "".join(f"{k} {v}\n" for k, v in schedule)).encode("ascii")
    return folder, out / name, scripts, generated, stimulus, "R45h-" + name, {"witness": ["states.f32"]}


def signed(data):
    h = sha256()
    for x in data:
        h.update(np.asarray(x, dtype="<f4").tobytes())
    return h.hexdigest()


def originals(old):
    traces = earlier.verified(old)
    return {
        name: {
            key: signed((table, load, state))
            for key, _, table, load, state in earlier.data(old / name / "states.f32", traces[name])
        }
        for name in earlier.CASES
    }, traces


def parse(folder, schedule):
    path = folder / "states.f32"
    raw = np.fromfile(path, dtype="<f4")
    require(path.stat().st_size == 4 * len(raw) and np.isfinite(raw).all(), "Non-finite observer")
    at = 0

    def get(*shape):
        nonlocal at
        end = at + int(np.prod(shape))
        block = raw[at:end].reshape(shape)
        at = end
        return block

    for key in schedule:
        k, _v = key
        midi, vel, speed, wires, n = map(float, get(5))
        require(
            (midi, vel) == key
            and speed > 0
            and n == int(n)
            and 2 <= n <= 96
            and wires == (1 if k < 29 else 2 if k < 41 else 3),
            "Unexpected note",
        )
        n = int(n)
        coeff = list(map(float, get(4)))
        require(min(coeff) > 0 and coeff[2] > 1, "Invalid felt")
        table = get(n, 15)
        force = get(earlier.CONTACT)
        state = get(len(earlier.MS), n, 4, 2)
        require(
            force.max() > 0
            and force.max() <= 950
            and force.min() >= 0
            and np.all(np.diff(table[:, 0]) > 0)
            and np.all(state[:, :, int(wires) : 3] == 0)
            and np.all(table[:, 7 + 2 * int(wires) : 13] == 0),
            "Invalid force, partial order, or inactive lane",
        )
        yield (key, int(wires), table, force, state), [speed, *coeff]
    require(at == len(raw), "Trailing data")


def data(root, out, old):
    start = panel.read(out / "start.json")
    _, schedule, selection = panel_inputs(root)
    require(
        selection == start["cohort"]
        and list(map(list, schedule)) == start["schedule"]
        and p.digest(old / "proof.json") == start["previous"],
        "Changed cohort",
    )
    prior, velocity = originals(old)
    hashes = {}
    receipts = {}
    records = {}
    for i, name in enumerate(ORDER):
        stamp = observation.verify(*setup(root, name, out, schedule))
        receipts[name] = stamp["result"]
        items = list(parse(out / name, schedule))
        records[name] = items
        for obs, launch in items:
            key, _wires, table, force, state = obs
            k, v = key
            if name in prior and v in earlier.VELOCITIES:
                expected = velocity[name][k - 21, earlier.VELOCITIES.index(v)]["speed"]
                require(
                    signed((table, force, state)) == prior[name][key] and expected == launch[0], "R45e changed"
                )
            pair = (i, key)
            hashes[pair] = (
                signed((launch, table, force, state)),
                signed((table, launch[:1], launch[2:])),
                launch[1],
            )
            for bit, off in ((1, k <= 26 or k >= 84), (2, k >= 55), (4, v >= 32)):
                if i & bit:
                    previous = hashes[(i ^ bit, key)]
                    if off:
                        require(previous[0] == hashes[pair][0], "Inactive bit changed response")
                    if bit < 4:
                        require(
                            previous[1] == hashes[pair][1] and previous[2] <= launch[1],
                            "Different launch or reduced stiffness",
                        )
    return records, {"start": p.digest(out / "start.json"), "observations": receipts}


def verified(root, out, old):
    records, proof = data(root, out, old)
    require(
        proof == panel.read(out / "proof.json")
        and p.digest(out / "proof.json") == panel.read(out / "end.json")["proof"],
        "Damaged capture",
    )
    return records


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("panel", type=Path)
    a.add_argument("out", type=Path)
    a.add_argument("--earlier", type=Path, default=DEFAULT)
    a.add_argument("--jobs", type=int, choices=(1, 2, 3), default=2)
    a.add_argument("--verify", action="store_true")
    opts = a.parse_args()
    root, out, old = opts.panel, opts.out, opts.earlier
    if not opts.verify:
        _, schedule, selection = panel_inputs(root)
        out.mkdir(parents=True)
        p.write_new(
            out / "start.json",
            {
                "cohort": selection,
                "schedule": schedule,
                "time": p.timestamp(),
                "jobs": opts.jobs,
                "previous": p.digest(old / "proof.json"),
            },
        )

        def launch(name):
            observation.run(*setup(root, name, out, schedule), jobs=1)
            return name

        with ThreadPoolExecutor(opts.jobs) as pool:
            for name in pool.map(launch, ORDER):
                print(name, flush=True)
        _, proof = data(root, out, old)
        p.write_new(out / "proof.json", proof)
        p.write_new(out / "end.json", {"time": p.timestamp(), "proof": p.digest(out / "proof.json")})
    result = verified(root, out, old)
    print(len(result), len(result["control"]), p.digest(out / "proof.json"))
