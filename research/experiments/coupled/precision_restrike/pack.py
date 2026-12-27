"""Bundle original observations only. No binaries or audio."""
from hashlib import sha256
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def pack(source, destination):
    names = ["summary.json", "checks.cpp"]
    names += [f"{label}/{file}" for label in ("control", "D1", "D3", "F1", "F3")
              for file in ("identity.json", "hammer.exit", "hammer.txt", "checks.txt", "sse.csv", "avx.csv")]
    with ZipFile(destination, "x") as archive:
        for name in names:
            archive.writestr(ZipInfo(name), (source / name).read_bytes(), compress_type=ZIP_DEFLATED)
    print(sha256(destination.read_bytes()).hexdigest())


if __name__ == "__main__":
    pack(Path(sys.argv[1]), Path(sys.argv[2]))
