"""R57b. Separate radiation, polarization splitting and tuning of wound unisons."""

from pathlib import Path

from research.experiments.unison49.model import FILE, SOURCE, THETA, TUNE
from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
PROJ = """            simd::set(z.pickup, i, pickup * (1 - cross));
            simd::set(z.hPickup, i, pickup * strings * cross * (1 - fraction));
            simd::set(z.side, i, side);"""
WEIGHT = "n > 1 && strings > 1 ? r.winding : 0.f"


def radiate(*, balance=False, parallel=False, mute_normal=False, mute_slide=False):
    yield Edit("physics/modes.h", "V commonLoss, pickup,", "V hDirection, commonLoss, pickup,")
    yield Edit(FILE, "mul(mul(hv, z.hPickup), splat(.75f))", "mul(mul(hv, z.hPickup), z.hDirection)")
    code = f"""
            const float blend = {WEIGHT};
            float direction = .75f;
            float a = 1.f, bGain = 1.f;
            if(blend>0.f) {{"""
    if balance:
        code += """
                const float y = std::sqrt(cross) / (std::sqrt(cross) + std::sqrt(1.f-cross));
                a = mix(1.f, (1.f-y)/(1.f-cross), blend);
                bGain = mix(1.f, y/cross, blend);"""
    if parallel:
        code += """
                const float tilt = side / (pickup * (1.f - cross));
                direction = mix(.75f, -tilt, blend);"""
    if mute_normal:
        code += "\n                a = 1.f-blend;"
    if mute_slide:
        code += "\n                bGain = 1.f-blend;"
    code += """
            }
            simd::set(z.hDirection, i, direction);
            simd::set(z.pickup, i, pickup * (1 - cross) * a);
            simd::set(z.hPickup, i, pickup * strings * cross * (1 - fraction) * bGain);
            simd::set(z.side, i, side * a);"""
    yield Edit(FILE, PROJ, code)


def split(portion):
    # Restore part or all of the reduction at the existing transition.
    # The explicit weight is the previously defined wound-string taper.
    return Edit(
        FILE,
        THETA,
        f"""const float liftSplit = {WEIGHT};
            const float original = (.38f + .0014f * std::min(fn, 1200.f)) *
                                   (.86f + .35f * std::cos(.043f * fn));
            float df = liftSplit > 0.f ? mix(split, original, {portion:.3f}f * liftSplit) : split;
            float hw = 2 * pi * (fn + df) * dt;""",
    )


UNLOCK = Edit(
    "parameters/regulation.h",
    "d *= locking * (1 + .24f",
    "d *= (strings>1 && winding>0 ? mix(locking,1.f,winding) : locking) * (1 + .24f",
)


def wire(factor):
    # Use the parent's F1 centres, resetting only the inter-string spread.
    # Compute the change in cents relative to fixed F1 for B_j without a series expansion.
    return Edit(
        FILE,
        TUNE,
        f"""float d = r.offsetCents(j, n, fn, b, strings);
                if(strings==2 && n>1 && r.winding>0.f){{
                    const float center = .5f * (r.offsetCents(0,1,f,b,2)+r.offsetCents(1,1,f,b,2));
                    const float tuned = center + {factor:.3f}f * (r.offsetCents(j,1,f,b,2)-center);
                    const double bj = double(b)*(1.+.015*(j-.5));
                    const double ratio = ((1.+bj*n*n)*(1.+b))/((1.+bj)*(1.+double(b)*n*n));
                    d = mix(d,tuned+float(600.*std::log2(ratio)),r.winding);
                }}""",
    )


SUITE = Suite(
    "R57b",
    SOURCE,
    (
        ("control", ()),
        ("null", tuple(radiate())),
        ("noNormal", tuple(radiate(mute_normal=True))),
        ("noSlide", tuple(radiate(mute_slide=True))),
        ("neither", tuple(radiate(mute_normal=True, mute_slide=True))),
        ("angle", tuple(radiate(parallel=True))),
        ("balance", tuple(radiate(balance=True))),
        ("aligned", tuple(radiate(parallel=True, balance=True))),
        ("partial", (split(0.5),)),
        ("full", (split(1.0),)),
        ("unlock", (UNLOCK,)),
        ("openBoth", (UNLOCK, split(1.0))),
        ("fixed", (wire(1.0),)),
        ("wide", (wire(2.0),)),
        ("combined", (*radiate(balance=True, parallel=True), split(0.5))),
    ),
    (Path(__file__), HERE / "plan.md", HERE.parent / "unison49/model.py"),
)
