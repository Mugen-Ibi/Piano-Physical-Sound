"""R55a. Separate rail momentum, stochastic onset and the time of contact with the keybed."""

from pathlib import Path

from research.experiments.sources54.model import ACTION, PARENT
from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
BLOCK = HERE / "touchdown.h"
BASE = """        const dsp::Vec4 railGain = _mm_set1_ps(key.actionGain);
        for (int i = 0; i < 3; ++i) {
            const dsp::Vec4 impulse = _mm_mul_ps(_mm_set1_ps(kick), key.action[i]);
            auto &railVelocity = actionModes[i].v;
            railVelocity = _mm_add_ps(railVelocity, _mm_mul_ps(impulse, railGain));
        }"""
PULSE = """        noise = std::min(.08f, noise + .0032f * speed * (1.f + 1.25f * unit((speed - 2.f) / 2.5f)));
        knock = std::min(.08f, knock + .0039f * speed);"""
SPLIT = (
    """        study55::Dose hit{kick, .0032f * speed * (1.f + 1.25f * unit((speed - 2.f) / 2.5f)),
                         .0039f * speed};
        if constexpr(defer!=0){
            const int shift=bottom.wait(speed);
            if(shift>0){
                study55::Dose late{};
                if(defer&1){late.rail=hit.rail;hit.rail=0;}
                if(defer&2){late.hiss=hit.hiss;hit.hiss=0;}
                if(defer&4){late.knock=hit.knock;hit.knock=0;}
                bottom.later(k-21,shift,late);
            }
        }
        exciteRail(k-21,hit);
    }
    void exciteRail(int index,study55::Dose hit){
        const auto &key=projection[index];
        const float kick=hit.rail;
"""
    + BASE
    + """
        const float before=noise;
        noise=std::min(.08f,noise+hit.hiss);
        if constexpr(opening) bottom.rise+=noise-before;
        knock=std::min(.08f,knock+hit.knock);"""
)
ADVANCE = """        if constexpr(defer!=0)
            bottom.advance([&](int index,study55::Dose hit){exciteRail(index,hit);});
        float rail = 0, railSide = 0;"""


def patch(old, new):
    return Edit(ACTION, old, new)


def change(defer=0, duration=0.0, opening=False):
    header = BLOCK.read_text(encoding="utf8").replace("#pragma once", "")
    yield patch("namespace piano::physics {", header + "\nnamespace piano::physics {")
    yield patch(
        "struct Action {",
        f"""struct Action {{
    study55::Touchdown bottom;
    static constexpr int defer={defer};
    static constexpr double spanMs={duration};
    static constexpr bool opening={str(opening).lower()};""",
    )
    yield patch("        bed.init(dt);", "        bottom.init(rate,defer!=0,spanMs);\n        bed.init(dt);")
    yield patch("        bed.reset();", "        bottom.reset();\n        bed.reset();")
    yield patch("        bed.cancel(midi);", "        bottom.cancel(midi-21);\n        bed.cancel(midi);")
    yield patch(BASE, "")
    yield patch(PULSE, SPLIT)
    yield patch("        float rail = 0, railSide = 0;", ADVANCE)
    yield patch(
        "        float action =",
        """        if constexpr(spanMs>0.) bottom.soften(rail,railSide);
        const float hiss=opening?bottom.opening(noise):noise;
        float action =""",
    )
    yield patch("mix(lp, felt, .9f) * noise +", "mix(lp, felt, .9f) * hiss +")


SUITE = Suite(
    "R55a",
    PARENT,
    (
        ("control", ()),
        ("null", tuple(change())),
        ("railOnly", tuple(change(1))),
        ("noiseOnly", tuple(change(2))),
        ("knockOnly", tuple(change(4))),
        ("lag", tuple(change(7))),
        ("short", tuple(change(0, 0.25))),
        ("span", tuple(change(0, 0.5))),
        ("longer", tuple(change(0, 1.0))),
        ("rise", tuple(change(opening=True))),
        ("cushion", tuple(change(0, 0.5, True))),
        ("joint", tuple(change(7, 0.5, True))),
    ),
    (Path(__file__), BLOCK, HERE / "plan.md", HERE.parent / "sources54" / "model.py"),
)
