"""Post hoc split of the three mechanical stems. Reuse only the control launches."""
import json
from pathlib import Path
import subprocess
import sys

import numpy as np

from research.framework.variant import files
from .analyze import FRAMES, KEYS, digest, directory, power, read, require, write_new
from .supplement import attack_body

HERE = Path(__file__).resolve().parent / "detail"
NAMES = ("rail", "noise", "frame", "bed", "short", "slow", "under")


def build(root, data):
    destination = root / "detail"
    destination.mkdir()
    control = root / "control"
    source = control / "source/engine"
    launches = "".join(f"{int(r['key'])} {float(r['speed']):.9g}\n" for r in data.flat)
    commands = [
        ["cmake", "-S", str(HERE), "-B", ".", "-A", "x64", f"-DENGINE={source}"],
        ["cmake", "--build", ".", "--config", "Release", "-j", "2"],
        [str(destination / "Release/action45.exe")],
    ]
    with (destination / "build.log").open("xb") as log:
        for command in commands:
            subprocess.run(command, check=True, cwd=destination, stdout=log, stderr=subprocess.STDOUT,
                           input=launches.encode() if command == commands[-1] else None)
    write_new(destination / "manifest.json", dict(control=digest(control / "manifest.json"),
              files=files(HERE), detail=digest(destination / "detail.bin"), commands=commands))


def inspect(root):
    data = read(root / "control")
    folder = root / "detail"
    if not folder.exists():
        build(root, data)
    manifest = json.loads((folder / "manifest.json").read_bytes())
    raw = folder / "detail.bin"
    require(manifest["control"] == digest(root / "control/manifest.json") and
            manifest["files"] == files(HERE) and manifest["detail"] == digest(raw), "detail identity")
    require(raw.stat().st_size == 176 * len(NAMES) * FRAMES * 2 * 4, "detail length")
    y = np.memmap(raw, dtype="<f4", mode="r", shape=(88, 2, len(NAMES), FRAMES, 2))
    errors, results = [], {}
    for i, key in enumerate(KEYS):
        levels = []
        for j, v in enumerate((12, 111)):
            t = data[i, j]["trace"].astype(float)
            components = y[i, j].astype(float)
            require(np.isfinite(components).all(), "nonfinite")
            active = [True, True, True, 44 <= key <= 83 and v == 111, key > 80, key > 87, key > 76]
            require([bool(np.any(z)) for z in components] == active, (key, v, "unexpected support"))
            for col, indices in ((4, slice(2)), (6, slice(2, 4)), (8, slice(4, 7))):
                expected = t[:, col:col+2]
                delta = expected - components[indices].sum(axis=0)
                error = (power(delta) / power(expected))**.5 if power(expected) else float(np.max(np.abs(delta)))
                require(error < 1e-4, (key, v, col, "stem reconstruction", error))
                errors.append(error)
            common = t[:, :2]
            def gain(stem):
                muted = (common - stem) * .70
                require(np.max(np.abs(muted)) < .68, "limiting")
                return attack_body(common * .70) - attack_body(muted)
            levels.append(np.array([gain(stem) for stem in components]))
        results[str(key)] = {name: dict(weak=levels[0][a].tolist(), strong=levels[1][a].tolist(),
                                        width=(levels[1][a]-levels[0][a]).tolist()) for a, name in enumerate(NAMES)}
    return dict(max_relative_rms=max(errors), manifest=digest(folder / "manifest.json"),
                script=digest(__file__), keys=results)


if __name__ == "__main__":
    folder = directory(sys.argv[1])
    payload = inspect(folder)
    path = folder / "detail.json"
    if path.exists():
        require(json.loads(path.read_bytes()) == payload, "detail changed")
    else:
        write_new(path, payload)
    print(path.name, digest(path), payload["max_relative_rms"])
    for band in (range(21, 45), range(45, 76), range(76, 109), range(88, 109)):
        print(band)
        for name in NAMES:
            records = [payload["keys"][str(k)][name] for k in band]
            print(name, *(np.median([r[stat] for r in records], axis=0).round(4)
                          for stat in ("weak", "strong", "width")))
