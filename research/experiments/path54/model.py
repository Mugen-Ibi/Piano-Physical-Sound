"""R54c. Replace the two direct-path scatterers while preserving all other radiation."""

from pathlib import Path

from research.experiments.sources54.model import PARENT
from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
PATH = HERE / "bend.h"
FIELD = "acoustics/field.h"
MID = "flexure[1].scatter(flexure[0].scatter(bridge, .57f), -.66f)"
SIDE = "flexure[3].scatter(flexure[2].scatter(.5f * (drive.left - drive.right), .57f), -.66f)"
DIFF = ".5f * (drive.left - drive.right)"


def patch(old, new):
    return Edit(FIELD, old, new)


def travel(d, kind, air=True):
    old = kind == "Air"
    source = PATH.read_text(encoding="utf8").replace("#pragma once", "")
    yield patch("namespace piano::acoustics {", source + "\nnamespace piano::acoustics {")
    yield patch("class Field {", "class Field {\n    std::array<path54::Path, 2> paths{};")
    config = f"        for(auto &p:paths) p.configure(rate,{d},path54::Shape::{kind},{str(air).lower()});"
    yield patch("        diffuse[0].tune(138, rate);", config + "\n        diffuse[0].tune(138, rate);")
    yield patch(
        "        radiation.reset();", "        for(auto &p:paths) p.reset();\n        radiation.reset();"
    )
    yield patch(MID, "paths[0].travel(" + (MID if old else "bridge") + ")")
    yield patch(SIDE, "paths[1].travel(" + (SIDE if old else DIFF) + ")")


SUITE = Suite(
    "R54c",
    PARENT,
    (
        ("control", ()),
        ("straight", (patch(MID, "bridge"), patch(SIDE, DIFF))),
        ("legacyAir", tuple(travel(32, "Air"))),
        ("xFlat", tuple(travel(32, "Uniform"))),
        ("xWave", tuple(travel(32, "Bending"))),
        ("yFlat", tuple(travel(505, "Uniform"))),
        ("yWave", tuple(travel(505, "Bending"))),
        ("xFree", tuple(travel(32, "Bending", False))),
    ),
    (Path(__file__), PATH, HERE / "plan.md", HERE.parent / "sources54" / "model.py"),
)
