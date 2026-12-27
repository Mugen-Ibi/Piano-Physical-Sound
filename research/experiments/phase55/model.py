"""R55g. Move only the pre-mixed hiss of one strike, keeping the random sequence."""

from pathlib import Path

from research.experiments.bottom55 import model as base
from research.framework.suite import Suite

HERE = Path(__file__).resolve().parent
FILES = (Path(__file__), HERE / "plan.md", *base.SUITE.files)
HISS = ".2f * mix(lp, felt, .9f) * noise"
STATE = """
    study55::Touchdown clock55;
    std::array<float, 39 * 96> line55{};
    int wait55{}, pos55{};
    float moved55{};
    float delay55(float raw){
        if (!wait55) return raw;
        const float y = line55[pos55];
        line55[pos55] = raw;
        if (++pos55 == wait55) pos55 = 0;
        return y;
    }"""


def edits():
    patch = base.patch
    header = base.BLOCK.read_text(encoding="utf8").replace("#pragma once", "")
    yield patch("namespace piano::physics {", header + "\nnamespace piano::physics {")
    yield patch("struct Action {", "struct Action {" + STATE)
    yield patch("        bed.init(dt);", "        clock55.init(rate,false,0.);\n        bed.init(dt);")
    yield patch("        bed.reset();", "        wait55 = pos55 = 0; moved55 = 0;\n        bed.reset();")
    yield patch(
        "        bed.cancel(k);",
        """        wait55 = clock55.wait(speed);
        pos55 = 0;
        line55.fill(0.f);
        bed.cancel(k);""",
    )
    yield patch(HISS + " +", "moved55 +")
    yield patch("        float action =", f"        moved55 = delay55({HISS});\n        float action =")


SUITE = Suite("R55g", base.PARENT, (("control", ()), ("sameHiss", tuple(edits()))), FILES)
