"""R41p. Apply one launch-gap change to the existing R41k full-engine observer."""

from __future__ import annotations

import argparse
import math
import struct
import subprocess
import time
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path

from research.benchmarks.attack.trace41 import collect as c
from research.framework import provenance as p
from research.framework import variant

HERE = Path(__file__).resolve().parent
KEYS = (52, 53, 54, 65)
HITS = (92, 125)
GAPS = (0, 25, 50, 100, 200)
ADDITIONAL = (1, 32, 64, 72, 97, 108, 111, 124, 126, 127)
OLD = "c99e61f4fe40c972ae5f7c94aee5077b1d625ad1afae1f61b2635897aa16d899"
CHANNELS = (2, c.STEPS, len(KEYS), 14)
ACTIVE = 257 * 127
require = c.require
read = c.load


def cases():
    yield "control", (53, 0, 0)
    for key in KEYS:
        for hit in HITS:
            for gap in GAPS:
                yield f"k{key}-n{hit}-g{gap}", (key, hit, gap)
    for hit in ADDITIONAL:
        yield f"k53-n{hit}-g100", (53, hit, 100)


def sources():
    files = [HERE / name for name in ("plan.md", "place.inc", "observe.py", "test_gap.py", "report.py")]
    files += [Path(x.__file__) for x in (p, variant)]
    return {
        "study": "R41p",
        "base": c.sources(),
        "design": {k: list(v) for k, v in cases()},
        "order": [k for k, _ in cases()],
        "reference": OLD,
        "files": {s.relative_to(p.ROOT).as_posix(): p.digest(s) for s in files},
    }


def edits():
    site = variant.Edit
    interface = '#include "atelier/atelier.h"'
    api = "namespace trace41 {"
    current = "        compression = 0;\n        stiffnessN = felt.stiffness"
    return c.changes() + [
        site("api/atelier.cpp", interface, interface + "\n" + c.source(HERE / "place.inc")),
        site("physics/strings.cpp", api, "namespace gap41 { void place(int,float&,float&); }\n" + api),
        site(
            "physics/strings.cpp",
            current,
            current.replace(
                "        stiffnessN", "        gap41::place(midi, xh, compression);\n        stiffnessN"
            ),
        ),
    ]


def driver():
    files = c.driver()
    original = files["contract.cpp"]
    start = "#undef ATELIER_SYMBOL"
    original = c.replace(
        original,
        start,
        start
        + """
    using GapStart = unsigned (*)(unsigned, unsigned, unsigned);
    using GapEnd = unsigned (*)();
    GapStart place = get<GapStart>("gap41Start");
    GapEnd finishGap = get<GapEnd>("gap41End");""",
    )
    call = "if (rate == 48000) decay(api, index, backend, rate);"
    original = c.replace(
        original,
        call,
        """if (rate == 48000) {
                        unsigned spec[3]{};
                        auto *input = std::fopen("case.bin", "rb");
                        require(input && std::fread(spec, sizeof(spec), 1, input) == 1 &&
                                std::fgetc(input) == EOF && !std::ferror(input) && !std::fclose(input), "gap input");
                        require(!api.place(spec[0], spec[1], spec[2]), "arming gap");
                        decay(api, index, backend, rate);
                        require(!api.finishGap(), "gap target not reached");
                    }""",
    )
    indices = ", ".join(str(k - 21) + "u" for k in KEYS)
    original = c.replace(
        original,
        '        require(std::fwrite(rows, sizeof(rows[0]), n, output) == n, "trace write");',
        """        for (unsigned i = 0; i < n; ++i)
            for (unsigned k : {"""
        + indices
        + """})
                require(std::fwrite(rows[i][k], sizeof(rows[i][k]), 1, output) == 1, "gap write");""",
    )
    return {**files, "contract.cpp": original}


def reference(host):
    import numpy as np

    report = p.ROOT / "research/measurements/rd07/reset-contacts.json"
    require(p.digest(report) == OLD, "R41o reference changed")
    path = c.ROOT / "k1" / host / "control/observed.bin"
    require(
        path.stat().st_size == 2 * c.STEPS * 88 * 56
        and p.digest(path) == read(report)["inputs"]["observers"][host],
        "R41k reference changed",
    )
    rows = np.memmap(path, "<f4", "r", shape=(2, c.STEPS, 88, 14))
    return np.take(rows, np.array(KEYS) - 21, axis=2), c.prior(host)


def build(folder):
    begin = time.monotonic()
    fixture = sources()
    variant.build(folder, c.REV, edits(), jobs=1)
    driver_path = folder / "driver"
    driver_path.mkdir()
    for name, data in driver().items():
        (driver_path / name).write_bytes(data.encode())
    options = [
        "cmake",
        "-S",
        "driver",
        "-B",
        "host",
        "-DCMAKE_BUILD_TYPE=Release",
        "-DATELIER_INCLUDE=" + str(folder / "source/engine/include"),
    ]
    if c.OS == "win":
        options += ["-A", "x64"]
    commands = [
        options,
        ["cmake", "--build", "host", "--config", "Release", "--target", "host_probe", "-j", "1"],
    ]
    with (folder / "host.log").open("xb") as stream:
        for cmd in commands:
            subprocess.run(cmd, cwd=folder, stdout=stream, stderr=subprocess.STDOUT, check=True)
    lib, exe = c.paths(folder, c.OS)
    require(fixture == sources() and lib == variant.verify(folder), "source or binary changed")
    p.write_new(
        folder / "built.json",
        {
            "time": p.timestamp(),
            "seconds": time.monotonic() - begin,
            "setup": commands,
            "fixtures": fixture,
            "variant": p.digest(folder / "finish.json"),
            "program": p.build_identity(exe),
            "log": p.digest(folder / "host.log"),
        },
    )


def check_build(folder, host):
    manifest = read(folder / "built.json")
    start, end = [read(folder / (s + ".json")) for s in ("start", "finish")]
    _, exe = c.paths(folder, host)
    entry = end["binary"]
    # Read the installed ELF payload itself when the symlink was created by WSL.
    binary = folder / "build" / entry["binary_subdirectory"] / entry["file"]
    require(
        manifest["variant"] == p.digest(folder / "finish.json")
        and end["start_sha256"] == p.digest(folder / "start.json")
        and entry["sha256"] == p.digest(binary)
        and manifest["program"]["sha256"] == p.digest(exe)
        and manifest["log"] == p.digest(folder / "host.log")
        and manifest["fixtures"] == sources(),
        "inconsistent build",
    )
    require(
        all((folder / "driver" / n).read_bytes() == text.encode() for n, text in driver().items())
        and start["inputs"] == variant.files(folder / "source/engine")
        and start["source"]["commit"] == c.REV
        and start["changes"] == list(map(asdict, edits()))
        and start["patch_sha256"] == p.digest(folder / "model.patch"),
        "different sources",
    )
    return p.digest(folder / "built.json")


def same(x, y):
    import numpy as np

    return np.array_equal(x.view("<u4"), y.view("<u4"))


def validate(x, old, spec):
    import numpy as np

    key, hit, gap = spec
    require(x.shape == old.shape == CHANNELS and x.dtype == old.dtype == np.float32, "wrong trace")
    require(
        np.isfinite(x).all()
        and (x[..., 7] >= 0).all()
        and (x[..., 7] <= 950).all()
        and (x[:, :ACTIVE, :, 13].view("<u4") == 1).all(),
        "invalid trace",
    )
    t = (hit - 1) * 257
    pos = KEYS.index(key)
    if not gap:
        require(same(x, old), "zero-gap mismatch")
        return
    for j in range(len(KEYS)):
        end = t if j == pos else c.STEPS
        require(same(x[:, :end, j], old[:, :end, j]), "history or unrelated key changed")
    start = old[:, t, pos]
    new = x[:, t, pos]
    g = np.float32(gap) * np.float32(1.0e-6)
    require(
        np.all(start[:, 1] == 0)
        and np.all(new[:, 1] == -g)
        and same(new[:, 8], start[:, 8] - g)
        and same(new[:, 2:7], start[:, 2:7])
        and same(new[:, 9], start[:, 9]),
        "wrong intervention",
    )
    idx = x[:, :ACTIVE:257, pos]
    prev = old[:, :ACTIVE:257, pos]
    require(
        same(idx[..., 2:7], prev[..., 2:7])
        and same(idx[..., 9], prev[..., 9])
        and np.count_nonzero(idx[..., 1]) == 2,
        "other launch parameters changed",
    )


def chunked(raw):
    headers = [[], []]
    pcm = [[], []]
    for width, h, w in c.parts(raw):
        headers[width - 1].append(h)
        pcm[width - 1].append(w)
    return headers, [b"".join(group) for group in pcm]


def audio(raw):
    import numpy as np

    headers, pcm = chunked(raw)
    return headers, np.stack([np.frombuffer(data, dtype="<f4").reshape(-1, 2) for data in pcm])


def inspect(folder, spec, observed, control):
    path = folder / "observed.bin"
    require(
        path.stat().st_size == math.prod(CHANNELS) * 4 and not (folder / "stderr.log").stat().st_size,
        "shape or host log",
    )
    if observed is not None:
        import numpy as np

        x = np.memmap(path, "<f4", "r", shape=CHANNELS)
        validate(x, observed, spec)
    require((folder / "case.bin").read_bytes() == struct.pack("<III", *spec), "input mismatch")
    raw = (folder / "abi.bin").read_bytes()
    if not spec[2]:
        require(raw == control, "zero-gap ABI")
    heads, signal = chunked(raw)
    base, ref = chunked(control)
    size = 8 * (ACTIVE + 144000)
    cut = 8 * (spec[1] - 1) * 257 if spec[2] else size
    for a, b in zip(signal, ref, strict=True):
        require(len(a) == len(b) == size and a[:cut] == b[:cut], "wrong PCM size or changed prefix")
        if observed is not None:
            require(np.isfinite(np.frombuffer(a, dtype="<f4")).all(), "nonfinite audio")
    status = []
    for width, (one, two) in enumerate(zip(heads, base, strict=True)):
        for n, (a, b) in enumerate(zip(one, two, strict=True)):
            require(a[:-56] == b[:-56], "event or header changed")
            if a != b:
                status.append((width, n))
    return {
        "files": {f: p.digest(folder / f) for f in ("observed.bin", "case.bin", "stderr.log")},
        "abi": sha256(raw).hexdigest(),
        "state": [list(v) for v in status],
    }


def drive(folder, host, verify):
    identity = check_build(folder, host)
    # The minimal Linux acquisition kit need not have NumPy. Both captures
    # go through the full cross-host validation before any analysis is saved.
    observed, control = reference(host) if verify else (None, c.prior(host))
    start = folder / "record.json"
    if not verify:
        p.write_new(start, {"time": p.timestamp(), "build": identity, "system": host})
    meta = read(start)
    require(meta["build"] == identity and meta["system"] == host, "wrong capture source")
    lib, exe = c.paths(folder, host)
    rows = {}
    for label, spec in cases():
        work = folder / label
        if not verify:
            work.mkdir()
            with (work / "case.bin").open("xb") as out:
                out.write(struct.pack("<III", *spec))
            with (work / "abi.bin").open("xb") as out, (work / "stderr.log").open("xb") as log:
                subprocess.run([exe, lib, "3"], cwd=work, stdout=out, stderr=log, check=True)
        rows[label] = inspect(work, spec, observed, control)
        if not verify and (label == "control" or len(rows) % 5 == 0):
            print(host, len(rows), label, flush=True)
    require(len(rows) == 51 and identity == check_build(folder, host), "coverage or source mismatch")
    result = {"start": p.digest(start), "cases": rows}
    if not verify:
        p.write_new(folder / "cases.json", result)
        p.write_new(folder / "end.json", {"time": p.timestamp(), "digest": p.digest(folder / "cases.json")})
    require(
        result == read(folder / "cases.json")
        and read(folder / "end.json")["digest"] == p.digest(folder / "cases.json"),
        "runs changed",
    )
    print(
        host,
        "verified" if verify else "captured",
        len(rows),
        sum(len(row["state"]) for row in rows.values()),
        p.digest(folder / "cases.json"),
    )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("action", choices=("build", "record", "verify"))
    opts = parser.parse_args()
    dest = opts.directory.resolve() / c.OS
    if opts.action == "build":
        build(dest)
        print(check_build(dest, c.OS))
    else:
        drive(dest, c.OS, opts.action == "verify")
