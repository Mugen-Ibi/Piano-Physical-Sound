"""R54b. Isolate seven inputs to the existing linear sound field before limiting."""

from pathlib import Path

from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
PARENT = "343395634626770e59993156249754617a36f763"
ACTION = "physics/action.h"
FILE = "piano.cpp"
PRE = Edit("acoustics/pickup.h", "return x < .68f ? a :", "return x < 1.e30f ? a :")
LINE = "auto z = field.project(drive, {path.pressure, path.railSide, path.caseMid, path.caseSide}, params);"
NEAR = "            action.addNearField(z.left, z.right);"
BLOCKS = {
    "direct": ("{l[i],r[i],0,0,bridge.upper[i],0,0}", "{}"),
    "plate": ("{0,0,bass[i],longBridge[i],0,0,0}", "{}"),
    "passive": ("{0,0,0,0,0,sym[i],symBass[i]}", "{}"),
    "noise": ("{}", "{path.pressure,0,0,0}"),
    "rail": ("{}", "{path.pressure,path.railSide,0,0}"),
    "frame": ("{}", "{0,0,path.caseMid,path.caseSide}"),
    "near": ("{}", "{}"),
}


def isolate(name):
    string, case = BLOCKS[name]
    yield PRE
    yield Edit(FILE, LINE, f"(void)drive; (void)path; auto z = field.project({string}, {case}, params);")
    if name != "near":
        yield Edit(FILE, NEAR, "")
    if name == "noise":
        yield Edit(
            ACTION, "* (knock + pedalBody + returnThump) + rail;", "* (knock + pedalBody + returnThump);"
        )
    elif name == "rail":
        yield Edit(ACTION, "return {action, railSide,", "return {rail, railSide,")


SUITE = Suite(
    "R54b",
    PARENT,
    (("control", ()), ("raw", (PRE,)), *((n, tuple(isolate(n))) for n in BLOCKS)),
    (Path(__file__), HERE / "plan.md"),
)
