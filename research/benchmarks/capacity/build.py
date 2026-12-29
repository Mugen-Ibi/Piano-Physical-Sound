"""Isolate an immutable Windows build and attach the same full-engine probe to it."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
WORK = ROOT / "artifacts/architecture/capacity"
A0 = "3d23db6335c78e36b7970b272bfe7355a397a8d8"
PROBE = ("CMakeLists.txt", "capacity.cpp", "echo.cpp")
WRAPPER = """cmake_minimum_required(VERSION 3.24)
project(Capacity LANGUAGES C CXX)
set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
set(CMAKE_CXX_STANDARD 20)
set(BUILD_TESTING OFF CACHE BOOL "")
set(ATELIER_BUILD_BENCHMARKS OFF CACHE BOOL "")
add_subdirectory(tree)
add_compile_options(/utf-8 /W4 /permissive- /EHsc /fp:precise)
add_compile_definitions(UNICODE _UNICODE _WIN32_WINNT=0x0A00 NOMINMAX WIN32_LEAN_AND_MEAN)
set(CAPACITY_ARCHIVE ON)
add_subdirectory(probe)
"""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def create(name):
    if not name or not all(c.isalnum() or c in "-_" for c in name):
        raise ValueError("Choose a new directory name (letters, numbers, '-' and '_')")
    folder = WORK / name
    folder.mkdir(parents=True)
    return folder


def build(args):
    revision = subprocess.check_output(["git", "rev-parse", "--verify", "--end-of-options",
                                        args.ref + "^{commit}"], cwd=ROOT, text=True).strip()
    if args.a0_sse and revision != A0:
        raise ValueError("Only the A0 archive accepts the SSE2 control patch")
    d = create(args.name)
    tree, probe = d / "tree", d / "probe"
    tree.mkdir()
    probe.mkdir()
    subprocess.run(["git", "archive", "--format=tar", "-o", d / "source.tar", revision], cwd=ROOT, check=True)
    subprocess.run(["tar.exe", "-xf", "source.tar", "-C", "tree"], cwd=d, check=True)
    for name in PROBE:
        shutil.copyfile(HERE / name, probe / name)
    (d / "CMakeLists.txt").write_text(WRAPPER, encoding="utf8", newline="\n")
    metadata = dict(revision=revision, archive=digest(d / "source.tar"), builder=digest(Path(__file__)),
                    probe={name: digest(probe / name) for name in PROBE})
    options = []
    if revision == A0:
        options.append("-DCAPACITY_A0=ON")
        if args.a0_sse:
            file = tree / "src/piano.cpp"
            query = b"IsProcessorFeaturePresent(PF_AVX2_INSTRUCTIONS_AVAILABLE) != 0"
            data = file.read_bytes()
            if data.count(query) != 1:
                raise ValueError("Unexpected A0 CPU query")
            file.write_bytes(data.replace(query, b"false"))
            options.append("-DCAPACITY_A0_SSE=ON")
            metadata["patch"] = dict(file="src/piano.cpp", old=query.decode(), new="false", result=digest(file))
    elif b"enum class Backend" not in (tree / "engine/include/atelier/piano.h").read_bytes():
        options.append("-DCAPACITY_A04=ON")
    metadata["options"] = options
    subprocess.run(["cmake", "-S", ".", "-B", "bin", "-A", "x64", *options], cwd=d, check=True)
    subprocess.run(["cmake", "--build", "bin", "--config", "Release", "-j", "2", "--target",
                    "capacity", "capacity_echo"], cwd=d, check=True)
    release = d / "bin/Release"
    metadata["executable"] = digest(release / "capacity.exe")
    score = tree / "examples/echo.piano"
    echo = subprocess.check_output([release / "capacity_echo.exe", score], cwd=d)
    (d / "echo.txt").write_bytes(echo)
    metadata.update(score=digest(score), events=digest(d / "echo.txt"))
    (d / "build.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf8", newline="\n")
    print(d)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ref")
    parser.add_argument("name")
    parser.add_argument("--a0-sse", action="store_true")
    build(parser.parse_args())
