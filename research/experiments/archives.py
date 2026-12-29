"""Preserve the exact source deltas of early CLI experiments after library extraction.

Build folders, compiler-generated data and recordings are never packaged.
The old executable consumes its named constants via its own environment at
process start. Never patch a tracked checkout or the product library.
"""
import argparse
import difflib
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile

from research.framework import provenance as ledger

ARCHIVES = {
    "R25a": ("0fd8577", "build-rd-couple"),
    "R25b": ("d2d21c0", "build-rd-rad25"),
    "R26b": ("d2d21c0", "build-rd-pair26"),
    "R26c": ("d2d21c0", "artifacts/rd07/r26c"),
}
FROZEN = ledger.ROOT/"research/measurements/rd07/legacy-variants.json"


def relevant(path):
    return (path == "CMakeLists.txt" or (path.startswith(("src/", "tests/")) and
            Path(path).suffix in (".h", ".cpp", ".inc", ".cu", ".c", ".cmake")))


def normalized(raw):
    return raw.replace(b"\r\n", b"\n")


def read_tree(root):
    paths = [root/"CMakeLists.txt", *(root/"src").rglob("*"), *(root/"tests").rglob("*")]
    return {p.relative_to(root).as_posix(): normalized(p.read_bytes())
            for p in paths if p.is_file() and relevant(p.relative_to(root).as_posix())}


def hashes(files):
    return {path: hashlib.sha256(raw).hexdigest() for path, raw in files.items()}


def archive(commit):
    raw = subprocess.check_output(["git", "archive", commit, "--", "src", "tests", "CMakeLists.txt"],
                                  cwd=ledger.ROOT)
    return tarfile.open(fileobj=io.BytesIO(raw))


def snapshot(name):
    revision, local = ARCHIVES[name]
    commit = ledger.git("rev-parse", "--verify", revision+"^{commit}")
    if not commit:
        raise ValueError(revision)
    with archive(commit) as tree:
        source = {m.name: normalized(tree.extractfile(m).read()) for m in tree
                  if m.isfile() and relevant(m.name)}
    root = ledger.ROOT/local
    active = read_tree(root/"tree")
    if source.keys() != active.keys():
        raise ValueError(f"Unexpected files {name} {sorted(active.keys() ^ source.keys())}")
    edits = {}
    for path, value in sorted(active.items()):
        if value == source[path]:
            continue
        left, right = (v.decode("utf8").splitlines(keepends=True) for v in [source[path], value])
        edits[path] = "".join(difflib.unified_diff(left, right, "a/"+path, "b/"+path))
    binary = root/("dynamic.exe" if name == "R25a" else "rad.exe" if name == "R25b" else "obj/Release/atelier.exe")
    return dict(commit=commit, source=hashes(active), changed=edits, binary=ledger.digest(binary))


def restore(record, dest):
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=False)
    with archive(record["commit"]) as tree:
        for member in tree:
            if not member.isfile():
                continue
            file = dest/member.name
            if not file.resolve().is_relative_to(dest):
                raise ValueError(member.name)
            file.parent.mkdir(parents=True, exist_ok=True)
            with file.open("xb") as f:
                f.write(normalized(tree.extractfile(member).read()))
    process_env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    process_env["GIT_CEILING_DIRECTORIES"] = str(dest.parent)
    for change in record["changed"].values():
        subprocess.run(["git", "apply", "--whitespace=nowarn", "-"], cwd=dest,
                       env=process_env, input=change.encode("utf8"), check=True)
    if hashes(read_tree(dest)) != record["source"]:
        raise ValueError("Restored source differs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--capture", action="store_true", help="Maintainer operation on original work areas")
    parser.add_argument("--only", choices=ARCHIVES, nargs="+", default=list(ARCHIVES))
    parser.add_argument("--record", type=Path, default=FROZEN)
    args = parser.parse_args()
    if args.capture:
        result = {name: snapshot(name) for name in args.only}
        ledger.write_new(args.out, result)
        for name, trial in result.items():
            print(name, trial["binary"], list(trial["changed"]))
    else:
        result = json.loads(args.record.read_bytes())
        for name in args.only:
            restore(result[name], args.out/name)
            print(name, len(result[name]["source"]), "files verified")
