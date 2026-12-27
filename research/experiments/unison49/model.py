"""R49a. Orthogonal perturbations of upper modes in three-string courses."""

from pathlib import Path

from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
SOURCE = "343395634626770e59993156249754617a36f763"
FILE = "physics/strings.cpp"
TUNE = "const float d = r.offsetCents(j, n, fn, b, strings);"
THETA = "float hw = 2 * pi * (fn + split) * dt;"


def lateral(mm):
    # Paraxial change in phase at the termination. Limit the high-frequency
    # extrapolation smoothly. The existing scalar second branch at F1 is unchanged.
    return Edit(
        FILE,
        THETA,
        f"""float separationHz = split;
            if (n > 1 && strings == 3) {{
                const float df = {mm:.7f}f * .001f * fn / length;
                separationHz += df / std::sqrt(1.f + df * df / 100.f);
            }}
            float hw = 2 * pi * (fn + separationHz) * dt;""",
    )


def wire(delta):
    # Relative variation in B at fixed F1. Opposite offsets cancel to first
    # order. No separate tuning knobs for note range, order or strike velocity.
    return Edit(
        FILE,
        TUNE,
        f"""float d = r.offsetCents(j, n, fn, b, strings);
                if (n > 1 && strings == 3) {{
                    const float spread = {delta:.7f}f * (j - 1.f);
                    const float bn = b * n * n;
                    d += 600.f * std::log2(((1 + bn * (1 + spread)) * (1 + b)) /
                                           ((1 + bn) * (1 + b * (1 + spread))));
                }}""",
    )


FUNDAMENTAL = Edit(
    FILE,
    TUNE,
    """const int ref = strings == 3 ? 1 : n;
                const float d = r.offsetCents(j, ref, fn, b, strings);""",
)


SUITE = Suite(
    "R49a",
    SOURCE,
    (
        ("control", ()),
        ("tuned", (FUNDAMENTAL,)),
        ("wire", (wire(0.04),)),
        ("shorter", (lateral(0.85),)),
        ("longer", (lateral(-0.85),)),
        ("both", (wire(0.04), lateral(0.85))),
        ("opposite", (wire(0.04), lateral(-0.85))),
    ),
    (Path(__file__), HERE / "plan.md"),
)
