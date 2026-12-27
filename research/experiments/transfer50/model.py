"""R50b. Change the command-to-launch law upstream of the action."""

from pathlib import Path

from research.experiments.return50 import model as action
from research.experiments.velocity.compliance45 import models as felt
from research.framework.suite import Suite
from research.framework.variant import Edit

HERE = Path(__file__).resolve().parent
BASE = action.BASE
END = "    return table;"
SOFT = felt.treatment(6)


def launch(curvature):
    """Constant multiplier on the odds of a normalized command, preserving both endpoints."""
    if curvature not in (2, 3):
        raise ValueError(curvature)
    body = f"""    for (int i = 2; i < 127; ++i) {{
        const float u = (i - 1.f) / 126.f;
        const float blend = u / (u + {curvature}.f * (1.f - u));
        table[i] = table[1] + (table[127] - table[1]) * blend;
    }}
"""
    return (Edit("parameters/touch.h", END, body + END),)


def cross():
    yield "control", ()
    for name, law in (("soft", SOFT), ("map2", launch(2)), ("map3", launch(3))):
        yield name, law
        yield name + "Drop", (*law, action.foot())
        yield name + "Half", (*law, *action.bed(0.5))
        if name == "map2":
            yield name + "Key", (*law, *action.bed(1.0))


FILES = tuple(dict.fromkeys((Path(__file__), HERE / "plan.md", Path(action.__file__), *felt.SUITE.files)))
SUITE = Suite("R50b", BASE, tuple(cross()), FILES)
# Only the launch controls are needed for the two single-strike velocity panels.
PANEL = Suite(
    SUITE.study,
    BASE,
    tuple((k, e) for k, e in SUITE.treatments if k in ("control", "soft", "map2", "map3")),
    FILES,
)
