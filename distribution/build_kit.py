"""Build a Windows x64 kit from an isolated git archive. No network or device access."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import zipfile
import zlib
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SONGS_07 = ("moonlight-iii", "echo", "platform", "prism", "spindle", "steps", "tide", "touch", "tram")
SONGS_08 = (*SONGS_07, "inside")
SONGS = (*SONGS_08, "release")
GUIDES = ("README.md", "MANUAL.md", "NOTICES.md", "CHANGELOG.md")
HALL = "moonlight-iii-hall.wav"


def require(ok, why):
    if not ok:
        raise ValueError(why)


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def inventory(folder):
    return {p.relative_to(folder).as_posix(): digest(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def runtime_names(songs=SONGS):
    return {
        "Piano.exe",
        "atelier.exe",
        "VERSION.txt",
        *GUIDES,
        *(f"examples/{s}.piano" for s in songs),
        *(f"Recordings/{s}.{ext}" for s in songs for ext in ("mid", "wav")),
        "Recordings/" + HALL,
    }


def sums(items):
    return "".join(f"{items[key]}  {key}\n" for key in sorted(items))


def archive(folder, output, stamp):
    # Fixed metadata, file order, and zip compression for byte comparisons.
    with zipfile.ZipFile(output, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                require(not f.is_symlink(), "Unexpected link")
                info = zipfile.ZipInfo(f.relative_to(folder.parent).as_posix(), stamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                with f.open("rb") as src, z.open(info, "w") as dest:
                    shutil.copyfileobj(src, dest, 1024 * 1024)
    with Path(str(output) + ".sha256").open("x", encoding="ascii", newline="\n") as f:
        f.write(sums({output.name: digest(output)}))


def text(cmd, cwd):
    return subprocess.check_output(cmd, cwd=cwd, encoding="utf-8").strip()


def write(path, data):
    with path.open("x", encoding="utf8", newline="\n") as f:
        f.write(data)


def make(out, ref, generator, parallel):
    require(os.name == "nt" and sys.maxsize > 2**32, "Use 64-bit Python on Windows")
    require(ref == "HEAD" or re.fullmatch(r"[0-9a-f]{7,40}", ref), "Specify a commit or HEAD")
    commit = text(["git", "rev-parse", "--verify", ref + "^{commit}"], ROOT)
    epoch = int(text(["git", "show", "-s", "--format=%ct", commit], ROOT))
    out.mkdir(parents=True, exist_ok=False)
    source = out / "Atelier-src"
    code = out / f"Atelier-src-{commit[:12]}.zip"
    subprocess.run(
        ["git", "archive", "--format=zip", "--prefix=Atelier-src/", "-o", code, commit], cwd=ROOT, check=True
    )
    with zipfile.ZipFile(code) as z:
        require(z.comment.decode("ascii") == commit, "Wrong source archive")
        z.extractall(out)
    require(
        Path(__file__).read_text(encoding="utf8") == (source / "distribution/build_kit.py").read_text(encoding="utf8"),
        "Run the builder at the selected commit",
    )
    write(Path(str(code) + ".sha256"), sums({code.name: digest(code)}))
    build = source / "build"
    root = build / "Atelier"
    env = dict(
        os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1"
    )
    env.pop("ATELIER_KEEP_RECORDINGS", None)
    timings = {}

    def run(name, cmd, *, cwd=source, extra=None):
        start = time.perf_counter()
        print(name, flush=True)
        with (out / (name + ".log")).open("xb") as stream:
            result = subprocess.run(
                cmd,
                cwd=cwd,
                env=env | (extra or {}),
                stdout=stream,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                check=False,
            )
        timings[name] = round(time.perf_counter() - start, 3)
        if result.returncode:
            raise RuntimeError(f"{name} exited {result.returncode}, see {out / (name + '.log')}")

    run(
        "configure",
        [
            "cmake",
            "-S",
            ".",
            "-B",
            "build",
            "-G",
            generator,
            "-A",
            "x64",
            "-DATELIER_BUILD_APPS=ON",
            "-DATELIER_BUILD_SHARED=ON",
            "-DBUILD_TESTING=ON",
            "-DATELIER_BUILD_BENCHMARKS=OFF",
            f"-DPython3_EXECUTABLE={sys.executable}",
        ],
    )
    run(
        "build",
        [
            "cmake",
            "--build",
            "build",
            "--config",
            "Release",
            "-j",
            str(parallel),
            "--",
            "/nologo",
            "/verbosity:minimal",
        ],
    )
    run(
        "install",
        ["cmake", "--install", "build", "--config", "Release", "--component", "Runtime", "--prefix", root],
    )
    require(
        set(inventory(root)) == {"Piano.exe", "atelier.exe", *(f"examples/{s}.piano" for s in SONGS)},
        "Stale runtime install",
    )
    for exe in ("Piano.exe", "atelier.exe"):
        require(digest(root / exe) == digest(build / "Release" / exe), "Wrong executable")
    version = text([root / "atelier.exe", "--version"], root)
    require(re.fullmatch(r"Atelier [0-9]+\.[0-9]+\.[0-9]+(?:-[a-z]+\.[0-9]+)?", version), "Version text")
    tag = version.split()[1]
    run(
        "ctest",
        [
            "ctest",
            "--test-dir",
            "build",
            "-C",
            "Release",
            "--no-tests=error",
            "--output-on-failure",
            "-j",
            str(min(4, parallel)),
            "--output-junit",
            out / "ctest.xml",
        ],
        extra={"ATELIER_KEEP_RECORDINGS": "1"},
    )
    require(any((source / "research/tests").glob("*_analysis.py")), "Missing analysis tests")
    run(
        "analysis",
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            "-m",
            "unittest",
            "discover",
            "-s",
            "research/tests",
            "-p",
            "*_analysis.py",
            "-v",
        ],
        extra={
            "ATELIER_LIBRARY": str(build / "Release/atelier_engine.dll"),
            "ATELIER_CLI": str(root / "atelier.exe"),
        },
    )
    # The only extra render is the existing 155% hall edition.
    records = root / "Recordings"
    shutil.copytree(build / "Recordings", records)
    run(
        "hall",
        [root / "atelier.exe", "render", "examples/moonlight-iii.piano", "Recordings/" + HALL, "--room", "155"],
        cwd=root,
    )
    run(
        "signals",
        [
            sys.executable,
            "-B",
            "-X",
            "utf8",
            "-m",
            "research.experiments.demo07.inspect_wav",
            "build/Atelier/Recordings",
            "-o",
            out / "signals.json",
        ],
    )
    for name in GUIDES:
        shutil.copyfile(source / "distribution/windows" / name, root / name)
    require(
        all(tag in (root / n).read_text(encoding="utf8") for n in ("README.md", "CHANGELOG.md")),
        "Guide version",
    )
    write(root / "VERSION.txt", f"{version}\nWindows x64\nSource {commit}\nStereo PCM 48000 Hz 24 bit\n")
    files = inventory(root)
    require(set(files) == runtime_names(), "Wrong distribution contents")
    write(root / "SHA256SUMS.txt", sums(files))
    packed = out / f"Atelier-{tag}-Windows-x64.zip"
    archive(root, packed, datetime.fromtimestamp(epoch, UTC).timetuple()[:6])
    configure = (out / "configure.log").read_text(encoding="utf8", errors="replace").splitlines()
    receipt = {
        "source": commit,
        "source_zip_sha256": digest(code),
        "version": tag,
        "zip_sha256": digest(packed),
        "zip_bytes": packed.stat().st_size,
        "files": files,
        "timings_s": timings,
        "python": sys.version.split()[0],
        "cmake": text(["cmake", "--version"], source).splitlines()[0],
        "generator": generator,
        "toolchain": [
            line
            for line in configure
            if line.startswith(("-- The CXX compiler identification is ", "-- Selecting Windows SDK version "))
        ],
        "git": text(["git", "--version"], ROOT),
        "zlib": zlib.ZLIB_RUNTIME_VERSION,
    }
    write(out / "receipt.json", json.dumps(receipt, sort_keys=True, indent=2) + "\n")
    print(packed, receipt["zip_bytes"], receipt["zip_sha256"])


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("destination", type=Path, help="New directory outside the exported source")
    a.add_argument("--ref", default="HEAD")
    a.add_argument("--generator", default="Visual Studio 18 2026")
    a.add_argument("-j", type=int, default=6)
    o = a.parse_args()
    if o.j < 1:
        a.error("positive parallelism required")
    make(o.destination.resolve(), o.ref, o.generator, o.j)
