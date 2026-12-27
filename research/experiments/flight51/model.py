"""R51b. Offline, causal discrete hammer approach before force onset."""

from pathlib import Path

from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
BASE = "343395634626770e59993156249754617a36f763"
STR = "physics/strings.cpp"
HERE_X = "        xh = sum(y) + bShape * bx;"
PAST = "        compression = 0;"
LIFE = "        contact = int((life ? .050f : .025f) / dt);"
FORCE = "        float freeCompression = xh + dt * vh - sum(projection) - (bc * bx + bs * bv) * bShape;"
LAYOUT = "    float pendingAxial{};"
STATE = (
    LAYOUT
    + """
    int approach{};
    float impactSpeed{}, slowing{};"""
)
UPDATE = (
    """        if (approach > 0)
            vh = impactSpeed + slowing * dt * (approach - .5f);
"""
    + FORCE
)
NEXT = "        xh += vh * dt;"
END = (
    NEXT
    + """
        if (approach > 0) {
            if (force > 0)
                approach = 0;
            else if (--approach == 0)
                vh = impactSpeed;
        }"""
)


def flight(mm, gravity, *, follows=False, only_repeat=False):
    # h = existing nominal impact speed for a stationary wire.
    # Resolve free flight as a number of mid-velocity steps. Keep the
    # contact horizon relative to the nominal impact, not note-on.
    distance = f"{mm / 1000:.7f}f" if not only_repeat else f"(life ? {mm / 1000:.7f}f : 0.f)"
    init = f"""        const float wire = sum(y) + bShape * bx;
        impactSpeed = vh;
        slowing = {gravity:.6f}f;
        const float gap = {distance};
        const float t = 2.f * gap / (vh + std::sqrt(vh * vh + 2.f * slowing * gap));
        approach = int(std::lround(t / dt));
        const float duration = dt * approach;
        const float travel = duration * (vh + .5f * slowing * duration);
        xh = {"wire - travel" if follows else "std::min(wire, -travel)"};"""
    return (
        Edit(STR, LAYOUT, STATE),
        Edit(STR, HERE_X, init),
        Edit(STR, PAST, "        compression = xh - wire;"),
        Edit(STR, LIFE, LIFE[:-1] + " + approach;"),
        Edit(STR, FORCE, UPDATE),
        Edit(STR, NEXT, END),
    )


G = 9.80665
SUITE = Suite(
    "R51b",
    BASE,
    (
        ("control", ()),
        ("null", flight(0, 0, follows=True)),
        ("plane", flight(0, 0)),
        ("relative", flight(1.5, G, follows=True)),
        ("short", flight(0.5, G)),
        ("ballistic", flight(1.5, G)),
        ("repeat", flight(1.5, G, only_repeat=True)),
        ("coast", flight(1.5, 0)),
    ),
    (Path(__file__), HERE / "plan.md"),
)
