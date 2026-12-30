"""Verify a release kit against its recorded masters and exercise the fresh extraction."""

import argparse
import json
import re
import struct
import subprocess
import zipfile
from collections import Counter
from pathlib import Path

from build_kit import (
    GUIDES,
    SONGS,
    SONGS_07,
    SONGS_08,
    digest,
    inventory,
    require,
    runtime_names,
    sums,
    text,
    write,
)


def pe64(app):
    with app.open("rb") as f:
        require(f.read(2) == b"MZ", "DOS header")
        f.seek(60)
        f.seek(struct.unpack("<I", f.read(4))[0])
        require(f.read(6) == b"PE\x00\x00\x64\x86", "Not an x64 application")


def read(path):
    return json.loads(path.read_bytes())


def repertoire(version):
    if version.startswith("0.7."):
        return SONGS_07
    if version.startswith(("0.8.", "0.9.", "0.10.", "0.11.", "0.12.")):
        return SONGS_08
    return SONGS


def check_masters(source, version, files):
    require(re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[a-z]+\.[0-9]+)?", version), "Invalid version")
    if version == "0.7.0-beta.1":
        # Preserve the evidence for both the archived source tree and the
        # reorganized development checkout carrying the same recording.
        records = source / "research/measurements"
        if not records.is_dir():
            records = source / "measurements"
        expected = {}
        for panel in ("f118", "w117"):
            lines = (records / "demo07" / f"{panel}.jsonl").read_bytes().splitlines()
            info = json.loads(lines[0])
            require(info["valid"], "Missing coverage evidence")
            for n, row in info["inputs"].items():
                expected[f"Recordings/{n}.wav"] = row["wav"]
                expected[f"examples/{n}.piano"] = row["score"]
        require(set(expected) == {f"Recordings/{n}.wav" for n in SONGS_07}
                | {f"examples/{n}.piano" for n in SONGS_07}, "Missing DEMO07 masters")
    else:
        # Independent exports were checked before the release commit.
        # Never infer a new master from the package being tested.
        record = read(source / "distribution/masters" / (version + ".json"))
        require(record["version"] == version, "Wrong master version")
        expected = record["files"]
        require(set(expected) == {p for p in runtime_names(repertoire(version))
                                  if p.startswith(("examples/", "Recordings/"))},
                "Incomplete recording inventory")
    for name, sha in expected.items():
        require(files[name] == sha, f"File differs from recorded master: {name}")
    return len(expected)


def retrieve(k, target):
    receipt = read(k / "receipt.json")
    version = receipt["version"]
    commit = receipt["source"]
    container = k / f"Atelier-{version}-Windows-x64.zip"
    code = k / f"Atelier-src-{commit[:12]}.zip"
    for f, expected in ((code, receipt["source_zip_sha256"]), (container, receipt["zip_sha256"])):
        require(digest(f) == expected, "Container differs from receipt")
        require(Path(str(f) + ".sha256").read_text("ascii") == sums({f.name: expected}), "Sidecar differs")
    require(container.stat().st_size == receipt["zip_bytes"], "Length differs")
    files = receipt["files"]
    songs = repertoire(version)
    require(set(files) == runtime_names(songs), "Unexpected receipt entries")
    target.mkdir(parents=True, exist_ok=False)
    folder = target / "Atelier"
    with zipfile.ZipFile(container) as z:
        names = ["Atelier/" + f for f in [*files, "SHA256SUMS.txt"]]
        require(Counter(z.namelist()) == Counter(names), "Unexpected entries or duplicates")
        z.extractall(target)
    actual = inventory(folder)
    actual.pop("SHA256SUMS.txt")
    require(actual == files and (folder / "SHA256SUMS.txt").read_text("ascii") == sums(files), "Payload")
    source = k / "Atelier-src"
    with zipfile.ZipFile(code) as z:
        require(z.comment.decode("ascii") == commit, "Source commit")
        for runtime, track in [(f"examples/{n}.piano", f"examples/{n}.piano") for n in songs] + [
            (n, "distribution/windows/" + n) for n in GUIDES
        ]:
            require((folder / runtime).read_bytes() == z.read("Atelier-src/" + track), track)
    require(
        (folder / "VERSION.txt").read_text("utf8").splitlines()[:3]
        == [f"Atelier {version}", "Windows x64", "Source " + commit],
        "Version note",
    )
    for name in ("Piano.exe", "atelier.exe"):
        pe64(folder / name)
        require(digest(source / "build/Release" / name) == files[name], "Does not match tested build")
    return receipt, folder


def check(k, target, device):
    receipt, folder = retrieve(k, target)
    files = receipt["files"]
    app = folder / "atelier.exe"
    source = k / "Atelier-src"
    require(text([app, "--version"], folder) == "Atelier " + receipt["version"], "CLI build mismatch")
    result = {"commit": receipt["source"], "kit": receipt["zip_sha256"], "songs": {}, "wasapi": None}
    result["checked_masters"] = check_masters(source, receipt["version"], files)

    def events(path):
        return list(map(json.loads, text([app, "events", path], folder).splitlines()))

    songs = repertoire(receipt["version"])
    for n in songs:
        score = f"examples/{n}.piano"
        midi = f"Recordings/{n}.mid"
        s, m = [json.loads(text([app, "check", path], folder)) for path in (score, midi)]
        require(
            s["warningCount"] == m["warningCount"] == 0 and s["notes"] == m["notes"],
            "Warnings or lost notes " + n,
        )
        a, b = events(score), events(midi)
        require(all(x[1:] == y[1:] for x, y in zip(a, b, strict=True)), "MIDI content " + n)
        ms = 1000 * max(abs(x[0] - y[0]) for x, y in zip(a, b, strict=True))
        kinds = Counter(x[1] for x in a)
        require(kinds[1] == kinds[0] == s["notes"] and ms < 0.5, "Missing key or timing " + n)
        result["songs"][n] = {
            "notes": s["notes"],
            "events": len(a),
            "cc": kinds[2],
            "max_error_ms": round(ms, 6),
            "positions": [p["positions"] for p in s["pedals"]],
            "velocity": s["velocity"],
            "peak_keys": s["peakKeys"],
        }
    # A fresh target outside the unpacked folder for the end-user exports.
    for cmd, ext in (("midi", "mid"), ("render", "wav")):
        item = target / ("試し書き 01." + ext)
        subprocess.run([app, cmd, "Atelier/examples/echo.piano", item.name], cwd=target, check=True, timeout=90)
        require(digest(item) == files["Recordings/echo." + ext], "Reproduction " + cmd)
    result["echo_exports_match"] = True
    if device:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = subprocess.SW_HIDE
        result["wasapi"] = []
        scores = [f"examples/{s}.piano" for s in songs] + ["Recordings/moonlight-iii.mid"]
        if len(scores) % 2:
            scores.append(f"Recordings/{songs[-1]}.mid")
        for first, second in zip(scores[::2], scores[1::2], strict=True):
            cmd = [folder / "Piano.exe", "--check-playback", first, second]
            subprocess.run(cmd, startupinfo=si, cwd=folder, check=True, timeout=60)
            result["wasapi"].append([first, second])
    require(
        inventory(folder) == files | {"SHA256SUMS.txt": digest(k / "Atelier-src/build/Atelier/SHA256SUMS.txt")},
        "Package changed while running",
    )
    write(target / "checked.json", json.dumps(result, indent=2, sort_keys=True) + "\n")
    print(
        receipt["source"],
        len(files) + 1,
        "files",
        len(songs),
        "scores",
        len(result["wasapi"] or []),
        "silent switches",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("build", type=Path, help="Local output of build_kit.py")
    p.add_argument("out", type=Path, help="Unused extraction directory")
    p.add_argument(
        "--device", action="store_true", help="Opt in to a silent WASAPI test using the default endpoint"
    )
    o = p.parse_args()
    check(o.build.resolve(strict=True), o.out.resolve(), o.device)
