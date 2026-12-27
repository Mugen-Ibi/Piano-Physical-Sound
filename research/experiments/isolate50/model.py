"""R50e. Independent launch, lifted-damper mechanics, and key-bed interventions."""

from pathlib import Path

from research.experiments.return50 import model as a
from research.experiments.transfer50 import model as b
from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
STR = "physics/strings.cpp"
LAUNCH = "vh = launchSpeed(speeds, velocity, soft, pressure);"
HALF = a.bed(0.5)
MAP = b.launch(3)
NO_FRAME = Edit(a.ACT, "if (back != 0) {", "if (false && back != 0) {")
NO_MODES = Edit(
    a.BED, "const dsp::Vec4 impulse = _mm_set1_ps(delta);", "const dsp::Vec4 impulse = _mm_setzero_ps();"
)


def split(active):
    # Keep the original table. Use the same interpolation on the alternate
    # table as R50b to keep all launch calculations bit comparable.
    body = MAP[0].after.removesuffix(b.END)
    prep = (
        """const float slow = launchSpeed(speeds, velocity, soft, pressure);
        auto table = speeds;
    """
        + body
        + """    const float fast = launchSpeed(table, velocity, soft, pressure);
        """
    )
    return (
        Edit(
            STR,
            LAUNCH,
            prep
            + (
                "vh = fast;\n        const float actionSpeed = slow;"
                if active
                else "vh = slow;\n        const float actionSpeed = fast;"
            ),
        ),
        Edit(STR, "liftFromKey = damperLift(vh);", "liftFromKey = damperLift(actionSpeed);"),
        Edit(STR, "        return vh;", "        return actionSpeed;"),
    )


def isolate(number):
    # Single-key diagnostic. Only the added low/mid return is present in
    # this range. Keep the previous strike and all pedal events intact.
    return (
        Edit(a.BED, "    Mask returning{};", "    Mask returning{};\n    int visits{};"),
        Edit(a.BED, "        returning = 0;", "        returning = 0;\n        visits = 0;"),
        Edit(
            a.BED,
            "float settle(int key, float pulse) {",
            f"float settle(int key, float pulse) {{\n        if (++visits != {number}) return 0;",
        ),
    )


SUITE = Suite(
    "R50e",
    a.BASE,
    (
        ("control", ()),
        ("half", HALF),
        ("active", (*HALF, *split(True))),
        ("motion", (*HALF, *split(False))),
        ("joint", (*HALF, *MAP)),
        ("map3", MAP),
        ("rail", (*HALF, NO_FRAME)),
        ("frame", (*HALF, NO_MODES)),
        ("first", (*HALF, *isolate(1))),
        ("second", (*HALF, *isolate(2))),
    ),
    (Path(__file__), HERE / "plan.md", Path(a.__file__), Path(b.__file__)),
)
