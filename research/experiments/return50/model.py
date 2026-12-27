"""R50a. Separate gravitational return of the key, damper collision and bed memory."""

from pathlib import Path

from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
BASE = "343395634626770e59993156249754617a36f763"
ACT = "physics/action.h"
BED = "physics/returns.h"
MASK = Edit(BED, "static constexpr int start = 71;", "static constexpr int start = 45;")
PULSE = "const float drive = pulse * .84f * trebleReturn(key) * unit((pulse - pulseFloor) / .001f);"
PUSH = "float amount = .0064f * std::min(1.6f, std::pow(speed / 1.54f, .9f)) * position;"


def bed(gain):
    # The energy of a fixed-length return can survive when the launch was slow.
    # Mix modal response powers with the existing upper action; no new audio noise.
    impulse = f"""const float high = pulse * .84f * trebleReturn(key) * unit((pulse - pulseFloor) / .001f);
        const float weight = ease((key - 44.f) / 12.f) * (1.f - trebleReturn(key));
        const float gravity = {gain:.5f}f * .84f * (pulseFloor + .001f) * weight;
        const float drive = gravity > 0 ? std::sqrt(high * high + gravity * gravity) : high;"""
    return MASK, Edit(BED, PULSE, impulse)


def foot():
    # Move the position-dependent mode participation, not the string damping.
    return Edit(
        BED,
        PUSH,
        PUSH
        + """
        const float drop = .0064f * .40f * position;
        amount = std::sqrt(amount * amount + drop * drop);""",
    )


# Remove only the radiation of the falling damper. Keep its flight and string losses.
NO_FOOT = Edit(
    ACT,
    "const dsp::Vec4 fall = returns.next(i);",
    "const dsp::Vec4 fall = _mm_mul_ps(_mm_setzero_ps(), returns.next(i));",
)
NO_ATTACK = Edit(ACT, "        bed.excite(k, speed);", "        // Diagnostic: no key-down drive into bed.")
FAST = Edit(
    BED, "rise.tune(i, hz, dt, loss + 31.f, weight, side);", "rise.tune(i, hz, dt, loss + 92.f, weight, side);"
)
# Keep the landing while suppressing key-down energy. This isolates a change
# of rise time on the shared resonances without changing the hammer.
SUITE = Suite(
    "R50a",
    BASE,
    (
        ("control", ()),
        ("noFoot", (NO_FOOT,)),
        ("noBed", (NO_ATTACK,)),
        ("drop", (foot(),)),
        ("half", bed(0.5)),
        ("key", bed(1.0)),
        ("keyDrop", (*bed(1.0), foot())),
        ("keyQuiet", (*bed(1.0), NO_ATTACK)),
        ("quick", (*bed(1.0), NO_ATTACK, FAST)),
    ),
    (Path(__file__), HERE / "plan.md"),
)
