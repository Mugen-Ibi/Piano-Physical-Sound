"""Keep original byte identities for studies run before Git normalized input line endings."""

from __future__ import annotations

import argparse
import io
import json
import re
import subprocess
import tarfile
from hashlib import sha256
from pathlib import Path

from .provenance import ROOT, write_new

SCOPE = ("CMakeLists.txt", "applications", "docs", "engine", "research", "tests")
LEGACY = ("benchmarks", "tools")


def tree(revision):
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Require a full commit")
    # Old manifests bind both the file bytes and the paths at that revision.
    # Measurement records have never been part of the source fingerprint.
    legacy = subprocess.check_output(
        ["git", "ls-tree", "--name-only", revision, "--", *LEGACY], cwd=ROOT, text=True
    ).splitlines()
    scope = (*SCOPE, *legacy)
    archive = subprocess.check_output(
        ["git", "archive", "--format=tar", revision, "--", *scope, ":(exclude)research/measurements"], cwd=ROOT
    )
    result = {}
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as source:
        for member in source:
            if member.isdir():
                continue
            name = member.name
            if (
                not member.isfile()
                or name.split("/")[0] not in scope
                or name.startswith("research/measurements/")
                or "\\" in name
                or ":" in name
                or ".." in name.split("/")
                or name in result
            ):
                raise ValueError(f"Unexpected entry {name}")
            result[name] = source.extractfile(member).read()
    return result


def recipe(clean, raw):
    if clean == raw:
        return None
    if b"\0" in raw or raw.replace(b"\r\n", b"\n") != clean or b"\r\n" in clean:
        raise ValueError("Content changed")
    lines = raw.split(b"\n")[:-1]
    indices = [i for i, part in enumerate(lines) if part.endswith(b"\r")]
    return {"sha256": sha256(raw).hexdigest(), "crlf": "all" if len(indices) == len(lines) else indices}


def apply(clean, item):
    if item["crlf"] == "all":
        raw = clean.replace(b"\n", b"\r\n")
    else:
        parts = clean.split(b"\n")
        for i in item["crlf"]:
            if type(i) is not int or not 0 <= i < len(parts) - 1:
                raise ValueError("Invalid line")
            parts[i] += b"\r"
        raw = b"\n".join(parts)
    if sha256(raw).hexdigest() != item["sha256"] or recipe(clean, raw) != item:
        raise ValueError("Cannot reproduce original")
    return raw


def fingerprint(files):
    h = sha256()
    for name in sorted(files):
        h.update(name.encode("utf8") + b"\0" + sha256(files[name]).digest())
    return h.hexdigest()


def capture(revision):
    files = tree(revision)
    changes = {}
    for name, clean in files.items():
        try:
            raw = (ROOT / name).read_bytes()
            item = recipe(clean, raw)
            if item is not None:
                changes[name] = item
                files[name] = apply(clean, item)
        except ValueError as exc:
            raise ValueError(f"Uncommitted difference: {name}") from exc
    return {
        "revision": revision,
        "files": len(files),
        "raw": fingerprint(files),
        "changes": changes,
        "schema": 1,
    }


def restore(record, output=None):
    files = tree(record["revision"])
    if record["schema"] != 1 or len(files) != record["files"]:
        raise ValueError("Changed scope")
    for name, item in record["changes"].items():
        files[name] = apply(files[name], item)
    if fingerprint(files) != record["raw"]:
        raise ValueError("Changed content or names")
    if output is not None:
        output.mkdir(parents=True, exist_ok=False)
        for name, raw in files.items():
            path = output / name
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(raw)
            if path.read_bytes() != raw:
                raise ValueError(f"Write failed: {name}")
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for action in ("record", "verify", "export"):
        child = sub.add_parser(action)
        child.add_argument("manifest", type=Path)
        if action == "export":
            child.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "record":
        rev = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=ROOT).strip()
        record = capture(rev)
        restore(record)
        write_new(args.manifest, record)
    else:
        record = json.loads(args.manifest.read_bytes())
        restore(record, getattr(args, "output", None))
    print(record["revision"], record["files"], len(record["changes"]), record["raw"])
