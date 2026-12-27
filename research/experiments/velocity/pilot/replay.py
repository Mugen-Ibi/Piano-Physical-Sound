"""R40b. Build only private copies of the two historical trials."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[3]
sys.path.insert(0, str(ROOT))
from research.framework import variant

REVISION = "343395634626770e59993156249754617a36f763"
CASES = {
    "first": {
        "keys": [0, 1, 2, 3, 4, 5],
        "spans": [10, 14, 50, 54],
        "extra": [20, 21, 24, 30, 31, 34, 40, 41, 44],
    },
    "scaled": {"group": [0, 6, 7], "spans": [10, 16, 50, 56]},
}
WIDTHS = (60, 100, 140)


def fingerprint(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def prepare(folder, phase):
    folder.mkdir()
    checkout = variant.checkout(REVISION, folder)
    dynamics_input = folder / "tests/dynamics.cpp"
    dynamics_input.parent.mkdir()
    dynamics_input.write_bytes(variant.git("show", REVISION + ":tests/dynamics.cpp"))
    inputs = json.loads((BASE / "summary.json").read_bytes())["inputs"]
    names = {"engine/" + s for s in variant.files(folder / "engine")} | {"tests/dynamics.cpp"}
    if names != set(inputs) or any(fingerprint(folder / s) != inputs[s] for s in names):
        raise ValueError("Unexpected archived inputs")
    (folder / "source.json").write_text(json.dumps(checkout, indent=2), encoding="utf8")
    src = folder / "engine/physics/strings.cpp"
    old = """const float pressure = launchPressure(velocity);
        vh = launchSpeed(speeds, velocity, soft, pressure);"""
    new = """const auto [pressure, speed] = study(speeds, velocity, soft, midi);
        vh = speed;"""
    text = src.read_text(encoding="utf-8")
    if text.count(old) != 1:
        raise ValueError(src)
    src.write_text('#include "../study.h"\n' + text.replace(old, new), encoding="utf-8")
    dynamics = dynamics_input.read_text(encoding="utf-8")
    for a, b in [("1u, 6u", "1u, 1u"), ("int main(", "int check(")]:
        if dynamics.count(a) != 1:
            raise ValueError(a)
        dynamics = dynamics.replace(a, b)
    (folder / "dynamics.cpp").write_text(dynamics, encoding="utf-8")
    if phase == "first":
        shutil.copyfile(BASE / "study.h", folder / "study.h")
    else:
        # Historical generator added an extra blank line after the second namespace.
        text = (BASE / "scaled.h").read_text(encoding="utf8")
        (folder / "study.h").write_text(text.rstrip() + "\n\n", encoding="utf8")
    for target in ["narrow", "pre", "probe"]:
        shutil.copyfile(BASE / (target + ".cpp"), folder / (target + ".cpp"))
    shutil.copyfile(BASE / "CMakeLists.txt", folder / "CMakeLists.txt")


def render(work, full):
    if (ROOT / "engine") in work.parents:
        raise ValueError("Work directory must be outside engine/")
    work.mkdir(parents=True)
    env = dict(os.environ, TEMP=str(work), TMP=str(work))

    def run(folder, target, filename, *args):
        exe = folder / "b" / "Release" / (target + ".exe")
        with (folder / filename).open("xb") as stream:
            subprocess.run([exe, *map(str, args)], env=env, stdout=stream, check=True)

    for phase, cases in CASES.items():
        folder = work / phase
        prepare(folder, phase)
        build = folder / "b"
        subprocess.run(
            [
                "cmake",
                "-S",
                folder,
                "-B",
                build,
                "-G",
                "Visual Studio 18 2026",
                "-A",
                "x64",
                "-DATELIER_BUILD_SHARED=OFF",
            ],
            env=env,
            check=True,
        )
        targets = ["narrow"]
        if phase == "first":
            targets.append("pre")
            if full:
                targets.append("probe")
        subprocess.run(
            ["cmake", "--build", build, "--config", "Release", "--parallel", "2", "--target", *targets],
            env=env,
            check=True,
        )

        if phase == "first":
            run(folder, "pre", "pre.jsonl")
        for name, args in cases.items():
            run(folder, "narrow", name + ".csv", *args)
    if full:
        for width in WIDTHS:
            run(work / "first", "probe", f"both{width}.jsonl", 4, 48000, 127, width)


def audit(work, expected, full):
    from digest import digest, read, spans
    from paired import paired

    actual = {"first": {}, "scaled": {}}
    controls = {}
    for phase, cases in CASES.items():
        for name in cases:
            key = f"{phase}/{name}.csv"
            path = work / key
            if fingerprint(path) != expected["csv"][key]:
                raise ValueError(f"CSV differs: {key}")
            rows = read(path)
            controls[phase, name] = {k: r for k, r in rows.items() if k[0] == 0}
            if name == "spans":
                result = spans(rows, 4 if phase == "first" else 6)
            else:
                result = digest(rows)
            actual[phase][name] = result
            if name == "keys":
                actual[phase]["paired"] = paired(rows)
    for x, y in [("keys", "group"), ("spans", "spans")]:
        if controls["first", x] != controls["scaled", y]:
            raise ValueError(("control mismatch", x, y))
    for name in ["pre", *([f"both{w}" for w in WIDTHS] if full else [])]:
        lines = (work / "first" / (name + ".jsonl")).read_text(encoding="ascii").splitlines()
        actual["first"][name] = [json.loads(line) for line in lines]
    for phase, records in actual.items():
        for name, result in records.items():
            if result != expected[phase][name]:
                raise ValueError(f"Summary differs: {phase}/{name}")
    print(
        "Matched 5 CSVs (12018 rows), 6 prechecks, 46 pairs and",
        "3 dynamics gates." if full else "no dynamics gates (skipped).",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--check", action="store_true", help="read existing outputs only")
    parser.add_argument("--skip-gates", action="store_true", help="omit 3 full dynamics sweeps")
    args = parser.parse_args()
    work = args.work.resolve()
    expected = json.loads((BASE / "summary.json").read_text(encoding="utf-8"))
    if not args.check:
        render(work, not args.skip_gates)
    audit(work, expected, not args.skip_gates)


if __name__ == "__main__":
    main()
