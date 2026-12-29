"""Only the isolated R32 copy has a path selector. Standard C ABI is unchanged."""

import sys
from pathlib import Path
from hashlib import sha256
import json

sys.path[:0] = [".", "research/tools"]
from research.framework import variant

from research.experiments.release import common

work = common.destination(sys.argv)
here = Path(__file__).resolve().parent
revision = "28792b5ffb145f3fac45e0058b59114240f156fc"


def changes():
    def action(a, b):
        return variant.Edit("physics/action.h", a, b)

    def field(a, b):
        return variant.Edit("acoustics/field.h", a, b)

    def piano(a, b):
        return variant.Edit("piano.cpp", a, b)

    return [
        piano(
            "namespace piano {",
            """namespace piano {
thread_local int path37 = 0;
#ifdef _WIN32
extern "C" __declspec(dllexport)
#else
extern "C" __attribute__((visibility("default")))
#endif
void path37_select(int mode) { path37 = mode; }""",
        ),
        field(
            "namespace piano::acoustics {",
            """namespace piano { extern thread_local int path37; }
namespace piano::acoustics {""",
        ),
        action(
            "namespace piano::physics {",
            """namespace piano { extern thread_local int path37; }
namespace piano::physics {""",
        ),
        # 0 baseline, 1 full before limiter. 2..7 isolated sources.
        piano(
            "const auto path = action.next(mechanical[i], events[i], i);",
            """auto path = action.next(mechanical[i], events[i], i);
            if (path37 == 2 || path37 == 3) path = {};""",
        ),
        piano("const acoustics::StringField drive{", "acoustics::StringField drive{"),
        piano(
            "auto z = field.project(drive,",
            """if (path37 == 2) drive.sympathetic = drive.sympatheticBass = 0;
            if (path37 == 3) drive.left = drive.right = drive.bass = drive.treble = drive.upper = 0;
            if (path37 >= 4 && path37 <= 7) drive = {};
            auto z = field.project(drive,""",
        ),
        piano(
            "action.addNearField(z.left, z.right);",
            "if (path37 < 2 || path37 > 4) action.addNearField(z.left, z.right);",
        ),
        action(
            "const dsp::Vec4 fall = returns.next(i);",
            """dsp::Vec4 fall = returns.next(i);
        if (path37 == 4)
            return {0, 0, dsp::sum4(fall), dsp::sum4(_mm_mul_ps(fall, returns.ring.side))};
        if (path37 >= 5 && path37 <= 7) fall = _mm_setzero_ps();""",
        ),
        action(
            "const float back = bed.settle(k,",
            """if (path37 == 6 || path37 == 7) return;
        const float back = bed.settle(k,""",
        ),
        action(
            "returnKick = std::min(.012f, returnKick + pulse);",
            "if (path37 != 7) returnKick = std::min(.012f, returnKick + pulse);",
        ),
        # 8 dry, 9 dry without plate, 10 dry without plate or board.
        field(
            "room.process(left, right, returnLevel);",
            "room.process(left, right, path37 >= 8 ? 0.f : returnLevel);",
        ),
        field(
            "float plateMid = .5f * (plateL + plateR);",
            "if (path37 >= 9) plateL = plateR = 0;\n        float plateMid = .5f * (plateL + plateR);",
        ),
        field(
            "float bodyOut = .56f * body",
            "if (path37 == 10) body = side = 0;\n        float bodyOut = .56f * body",
        ),
        field(
            "constexpr float headroom = .70f;",
            """constexpr float headroom = .70f;
        if (path37) {
            *out++ = sample.left * gain * headroom;
            *out++ = sample.right * gain * headroom;
            return;
        }""",
        ),
    ]


def check(tag):
    info = variant.identity(work / tag)
    assert info["source"]["commit"] == revision
    assert info["changes"] == [vars(e) for e in (changes() if tag == "probe" else [])]
    return variant.verify(work / tag)


def frozen():
    return {
        p.name: sha256(p.read_bytes()).hexdigest()
        for p in [
            Path(common.__file__),
            *(here / name for name in ["plan.md", "models.py", "study.py", "summary.py"]),
        ]
    }


if __name__ == "__main__":
    for tag in ("baseline", "probe"):
        if not (work / tag).exists():
            variant.build(work / tag, revision, changes() if tag == "probe" else [], jobs=2)
        check(tag)
    with (work / "freeze.json").open("x") as f:
        json.dump(frozen(), f, indent=2)
