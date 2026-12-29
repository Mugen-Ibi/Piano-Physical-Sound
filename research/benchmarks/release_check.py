"""Compare actual A03/A05 files, SDK test logs and same-width native sweeps.

The primary comparison is byte exact, including score inputs. An extra capture
with different text line endings can be recorded only alongside that comparison.
Log summaries describe the retained builds. They do not attest build provenance.
"""

import argparse
import re
import subprocess
import sys
from hashlib import sha256
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine_grid
import equivalence as eq
import snapshot

from research.framework.provenance import write_new


def git(*args):
    return subprocess.check_output(["git", *args], cwd=eq.ROOT)


def suite(root):
    tests = {}
    for platform, n in (("win", 24), ("linux", 20)):
        for suffix, needed in (("", [n]), ("-sdk2", [3, 1])):
            path = root / (platform + suffix + ".log")
            text = path.read_text(encoding="utf8")
            passed = [
                int(m)
                for m in re.findall(
                    r"^100% tests passed(?:, 0 tests failed)? out of (\d+)\s*$", text, flags=re.MULTILINE
                )
            ]
            reports = re.findall(r"^\d+% tests passed\b", text, flags=re.MULTILINE)
            eq.require(
                passed == needed and len(reports) == len(needed) and "The following tests FAILED" not in text,
                "Check results in " + str(path),
            )
            tests[path.name] = {"groups": passed, "sha256": eq.digest(path)}
    return tests


def inputs(ref, folder, revision):
    demos = ref["examples"]
    names = sorted(p.name for p in folder.glob("*.piano"))
    eq.require([r["score"] for r in demos] == names and len(names) == 9, "Score list")
    for item in demos:
        path = folder / item["score"]
        eq.require(
            sha256(git("show", revision + ":examples/" + item["score"])).hexdigest() == item["input"]
            and eq.digest(path) == item["input"],
            "Changed reference " + item["score"],
        )


def verify_grid(path, grid):
    checks = list(product(("sse2", "avx2"), engine_grid.RATES, engine_grid.STRIKES))
    for row, (backend, hz, (v, pedal, soft)) in zip(grid["sweeps"], checks, strict=True):
        identity = tuple(row[k] for k in ("backend", "hz", "velocity", "pedal", "soft"))
        eq.require(
            identity == (backend, hz, v, pedal, soft)
            and 0 < row["peak"] <= 1
            and row["frames"] == hz // 5 * 88,
            "Wrong sweep",
        )
    eq.require(
        grid["buffers"] == 4928
        and grid["frames"] == 68080320
        and eq.digest(HERE / "engine_grid.py") == grid["fixture"]
        and grid["library"] == eq.digest(path),
        "Wrong ABI sweep geometry or instrument",
    )


def capture(root, folder, reference):
    snap = eq.snapshot(root / folder, reference)
    eq.require(
        snap["fixture"] == eq.digest(HERE / "snapshot.py")
        and snap["probe"] == eq.digest(root / "win/Release/perf.exe")
        and snap["cli"] == eq.digest(root / "win/Release/atelier.exe"),
        "Changed snapshot binary",
    )
    return dict(**snap, record=eq.digest(root / folder / "snapshot.json"))


def build(root, description, artifact, ref, grid):
    exe = root / "win/Release"
    cases = eq.read(root / "grid.json")
    verify_grid(exe / "atelier_engine.dll", cases)
    rev = git("rev-parse", "--verify", "--end-of-options", description + "^{commit}").decode().strip()
    return {
        "revision": rev,
        "tree": git("rev-parse", rev + ":engine").decode().strip(),
        "tests": suite(root),
        "grid": eq.grid(root / "grid.json", grid),
        "grid_record": eq.digest(root / "grid.json"),
        "signal": capture(root, artifact, ref),
    }


def compare_extra(candidate, inputs_dir, alternate, scores, ref):
    # This path never authorizes a change in raw signal, WAV, MIDI or
    # primary input. Keep both score hashes and the exact-matching recapture.
    trial = eq.read(candidate / alternate / "snapshot.json")
    diffs = {}
    for x, y in zip(ref["examples"], trial["examples"], strict=True):
        key = x["score"]
        eq.require(dict(y, input=x["input"]) == x, "Different demo output " + key)
        a = (inputs_dir / key).read_bytes()
        b = (scores / key).read_bytes()
        eq.require(
            sha256(a).hexdigest() == x["input"] and sha256(b).hexdigest() == y["input"],
            "Different score files " + key,
        )
        eq.require(a.replace(b"\r\n", b"\n") == b.replace(b"\r\n", b"\n"), "Not a line ending change")
        if a != b:
            diffs[key] = {
                "primary": x["input"],
                "extra": y["input"],
                "crlf": [a.count(b"\r\n"), b.count(b"\r\n")],
            }
    return {
        "changed_inputs": diffs,
        "capture": capture(candidate, alternate, dict(ref, examples=trial["examples"])),
    }


def check(base, candidate, before, after, reference_scores, primary="win-reference", extra=None, local=None):
    grid, ref = eq.read(base / "grid.json"), eq.read(base / "win-signal/snapshot.json")
    expected = [list(k) for k in snapshot.cases()]
    eq.require(len(expected) == 76 and [x["case"] for x in ref["buffers"]] == expected, "Probe cases")
    for record in ref["buffers"]:
        mode, _, block, _, count = record["case"]
        eq.require(record["bytes"] == block * count * (16 if mode in ("sse", "avx") else 8), "Truncated probe")
    for rev in (before, after):
        inputs(ref, reference_scores, rev)
    out = {
        "schema": 1,
        "method": eq.digest(Path(__file__)),
        "verifier": eq.digest(HERE / "equivalence.py"),
        "before": build(base, before, "win-signal", ref, grid),
        "after": build(candidate, after, primary, ref, grid),
    }
    if extra:
        out["extra"] = compare_extra(candidate, reference_scores, extra, local, ref)
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for k in ("base", "candidate", "reference_scores", "output"):
        p.add_argument(k, type=Path)
    p.add_argument("--before", required=True)
    p.add_argument("--after", required=True)
    p.add_argument("--primary", default="win-reference")
    p.add_argument("--extra")
    p.add_argument("--scores", type=Path, default=eq.ROOT / "examples")
    a = p.parse_args()
    data = check(a.base, a.candidate, a.before, a.after, a.reference_scores, a.primary, a.extra, a.scores)
    write_new(a.output, data)
    print(data["after"]["grid"], data.get("extra", {}).get("changed_inputs"))
