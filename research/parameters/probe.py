"""Compile a numerical probe against one verified variant's actual headers."""
import argparse
from pathlib import Path
import os
import subprocess

from research.framework import provenance as log
from research.framework import variant


def probe(source, dest, grids=("scale",)):
    model = variant.identity(source)
    if not grids or not set(grids) <= {"scale", "modes", "touch"}:
        raise ValueError("Choose scale, modes or touch")
    dest.mkdir(parents=True)
    design = log.ROOT / "research"
    engine = (source / "source" / "engine").resolve()
    build = dest / "build"
    commands = [
        ["cmake", "-S", design, "-B", build, "-DATELIER_MODEL_DIR=" + str(engine), "-DCMAKE_BUILD_TYPE=Release"],
        ["cmake", "--build", build, "--config", "Release", "--target", "coefficients", "-j", "1"],
    ]
    if os.name == "nt":
        commands[0].extend(["-A", "x64"])
    with (dest/"build.log").open("xb") as f:
        for command in commands:
            subprocess.run(command, check=True, stdout=f, stderr=subprocess.STDOUT)
    exe = build / ("Release/coefficients.exe" if os.name == "nt" else "coefficients")
    hashes = {}
    for grid in grids:
        data = subprocess.check_output([exe, grid]).replace(b"\r\n", b"\n")
        file = dest/(grid+".csv")
        with file.open("xb") as f:
            f.write(data)
        hashes[grid] = log.digest(file)
    if variant.identity(source) != model:
        raise ValueError("Model changed during measurement")
    record = dict(schema=1, model=model, export=hashes, probe=log.digest(__file__),
                  cmake=log.digest(design/"CMakeLists.txt"),
                  tool=log.digest(design/"parameters/coefficients.cpp"), binary=log.build_identity(exe))
    log.write_new(dest/"probe.json", record)
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("variant", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--grids", nargs="+", default=["scale"])
    args = parser.parse_args()
    print(probe(args.variant, args.out, args.grids)["export"])
