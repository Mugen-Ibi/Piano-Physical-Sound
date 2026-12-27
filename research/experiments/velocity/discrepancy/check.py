"""R28 と R40b の仕事補正順、演算順の交差試験。"""

import os
import subprocess
import sys
from pathlib import Path

if not __debug__:
    raise RuntimeError("Replay needs the numerical assertions enabled")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path.insert(0, str(HERE.parent / "pilot"))
import replay

# 1 は R40b の案1をそのまま通す。6,7,8 はこの診断だけで用いる番号。
TRIAL = """
    if (variant >= 6) {
        auto apply = [&](float x) {
            if (variant == 6) {
                const float z=std::max(0.f,1-x*x/q2);
                return x*std::sqrt(1+1.5f*z*z);
            }
            const float gravity=9.80665f*((M+1.5f)/(M+1.f));
            const float cutoff=.002f*gravity*(2.f);
            const float ratio=x*x/cutoff;
            if (ratio>=1) return x;
            const float reserve=(1-ratio)*(1-ratio);
            return x*std::sqrt(1+1.5f*reserve);
        };
        const int i=int(v);
        float h=variant==7 ? apply(initial) :
            mix(apply(speeds[i]),apply(speeds[std::min(i+1,127)]),v-i);
        return {cmd,h*(1-mix(.12f,.24f,cmd)*soft)};
    }
"""


def build(work, previous=False):
    work.mkdir(parents=True)
    folder = work / "run"
    replay.prepare(folder, "first")
    if previous:
        name = "engine/parameters/regulation.h"
        old = subprocess.check_output(["git", "show", "28792b5^:" + name], cwd=ROOT)
        (folder / name).write_bytes(old)
    study = folder / "study.h"
    src = study.read_text(encoding="utf8")
    anchor = "    const float z="
    assert src.count(anchor) == 1
    study.write_text(src.replace(anchor, TRIAL + anchor), encoding="utf8")
    env = dict(os.environ, TEMP=str(work), TMP=str(work))
    b = folder / "b"
    subprocess.run(
        [
            "cmake",
            "-S",
            folder,
            "-B",
            b,
            "-G",
            "Visual Studio 18 2026",
            "-A",
            "x64",
            "-DATELIER_BUILD_SHARED=OFF",
        ],
        env=env,
        check=True,
        cwd=work,
    )
    subprocess.run(
        ["cmake", "--build", b, "--config", "Release", "--parallel", "2", "--target", "narrow"],
        env=env,
        check=True,
        cwd=work,
    )
    with (work / "keys.csv").open("xb") as out:
        subprocess.run(
            [b / "Release/narrow.exe", "1", "6", "7", "8"], stdout=out, env=env, check=True, cwd=work
        )


if __name__ == "__main__":
    work = ROOT / "artifacts/rd07/repeat28" / sys.argv[1]
    if not sys.argv[1].isalnum():
        raise ValueError(sys.argv[1])
    build(work)
    build(work / "prior", True)
