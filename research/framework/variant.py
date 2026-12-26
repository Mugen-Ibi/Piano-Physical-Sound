"""Build an isolated engine from a recorded Git revision and small source edits."""
from dataclasses import asdict, dataclass
from difflib import unified_diff
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import time

from .provenance import ROOT, build_identity, digest, environment, timestamp, write_new


@dataclass(frozen=True)
class Edit:
    path: str  # relative to engine/
    before: str
    after: str

    def apply(self, text):
        if not self.before or self.before == self.after or text.count(self.before) != 1:
            raise ValueError(f"Expected one unmodified anchor in {self.path}")
        return text.replace(self.before, self.after)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def checkout(revision, dst):
    commit = git("rev-parse", "--verify", "--end-of-options", revision+"^{commit}").decode().strip()
    archive = git("archive", "--format=tar", commit, "--", "engine")
    with tarfile.open(fileobj=io.BytesIO(archive)) as tf:
        for member in tf:
            if member.isdir():
                continue
            path = dst / member.name
            if not member.isfile() or not path.resolve().is_relative_to((dst/"engine").resolve()):
                raise ValueError(member.name)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as out:
                out.write(tf.extractfile(member).read())
    return dict(commit=commit, engine_tree=git("rev-parse", commit+":engine").decode().strip(),
                archive_sha256=sha256(archive).hexdigest())


def patch(engine, edits):
    changed = {}
    for edit in edits:
        path = engine/edit.path
        if not path.resolve().is_relative_to(engine.resolve()) or not path.is_file():
            raise ValueError(edit.path)
        if edit.path not in changed:
            changed[edit.path] = path.read_text(encoding="utf8")
        text = edit.apply(path.read_text(encoding="utf8"))
        path.write_text(text, encoding="utf8", newline="\n")
    return "".join("".join(unified_diff(before.splitlines(True),
        (engine/name).read_text(encoding="utf8").splitlines(True),
        fromfile="a/engine/"+name, tofile="b/engine/"+name)) for name, before in sorted(changed.items()))


def files(engine):
    return {p.relative_to(engine).as_posix(): digest(p) for p in sorted(engine.rglob("*")) if p.is_file()}


def build(directory, revision, edits, *, jobs=2):
    """Never patch a working checkout. Every attempt has its own source, build, log and result."""
    directory = Path(directory).resolve()
    directory.mkdir(parents=True)
    source = directory/"source"
    engine = source/"engine"
    start = time.monotonic()
    manifest = dict(schema=1, created=timestamp(), source=checkout(revision, source),
                    host=environment(), changes=list(map(asdict, edits)))
    diff = directory/"model.patch"
    diff.write_text(patch(engine, edits), encoding="utf8", newline="\n")
    manifest.update(patch_sha256=digest(diff), inputs=files(engine))
    cmake = ["cmake", "-S", "source/engine", "-B", "build", "-DCMAKE_BUILD_TYPE=Release",
             "-DATELIER_BUILD_SHARED=ON"]
    if os.name == "nt":
        cmake += ["-A", "x64"]
    commands = [cmake, ["cmake", "--build", "build", "--config", "Release",
                        "--target", "atelier_engine", "-j", str(jobs)]]
    manifest["commands"] = commands
    write_new(directory/"start.json", manifest)
    with (directory/"build.log").open("xb") as log:
        for command in commands:
            subprocess.run(command, cwd=directory, stdout=log, stderr=subprocess.STDOUT, check=True)
    library = directory/"build"/("Release/atelier_engine.dll" if os.name == "nt" else "libatelier_engine.so")
    write_new(directory/"finish.json", dict(schema=1, start_sha256=digest(directory/"start.json"),
              seconds=time.monotonic()-start, binary=build_identity(library), path=library.relative_to(directory).as_posix()))
    return library


def verify(directory):
    directory = Path(directory).resolve()
    start = json.loads((directory/"start.json").read_bytes())
    end = json.loads((directory/"finish.json").read_bytes())
    path = directory/end["path"]
    if not (path.resolve().is_relative_to(directory) and end["start_sha256"] == digest(directory/"start.json")
            and digest(path) == end["binary"]["sha256"]
            and digest(directory/"model.patch") == start["patch_sha256"]
            and files(directory/"source/engine") == start["inputs"]):
        raise ValueError(f"Variant changed {directory}")
    return path


def identity(directory):
    verify(directory)
    start = json.loads((directory/"start.json").read_bytes())
    return dict(source=start["source"], changes=start["changes"], patch_sha256=start["patch_sha256"],
                finish_sha256=digest(directory/"finish.json"))
