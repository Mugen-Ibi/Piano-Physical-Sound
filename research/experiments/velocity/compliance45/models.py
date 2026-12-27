"""R45f. Intervene only on launch, outer felt, and low-register compliance."""

from pathlib import Path

from research.framework.suite import Suite
from research.framework.variant import Edit

from ..weak import models as earlier

HERE = Path(__file__).resolve().parent
ORDER = ("control", "noS", "noL", "none", "curve", "curve-noS", "curve-noL", "curve-none")
SURFACE = """        const float surface = ease((midi - 26.f) / 16.f) * (1 - ease((midi - 65.f) / 19.f));
"""
MULTIPLY = """        compaction *= 1 - .28f * surface * (1 - ease((vh - .75f) / 2.75f)) * (1 - shiftLoss);
"""
LOW = """        const float lowFelt = 1 - ease((midi - 39.f) / 16.f);
        compaction *= 1 - .50f * lowFelt * (1 - ease((vh - .75f) / 2.75f)) / (1 + 2.25f * vh * vh);
"""


def treatment(i):
    if not 0 <= i < 8:
        raise ValueError(i)
    changes = earlier.edits("curve" if i & 4 else "control")
    remove = ([SURFACE, MULTIPLY] if i & 1 else []) + ([LOW] if i & 2 else [])
    return tuple(changes + [Edit("parameters/felt.h", anchor, "") for anchor in remove])


SUITE = Suite(
    "R45f",
    earlier.SOURCE,
    tuple((n, treatment(i)) for i, n in enumerate(ORDER)),
    (HERE / "plan.md", Path(__file__), Path(earlier.__file__), Path(earlier.prior.__file__)),
)


def invariant(row, previous):
    pcm = [row[n]["pcm"] for n in ORDER]
    for i in (0, 4):
        if pcm[i] != previous[ORDER[i]]["hash"]:
            raise ValueError(f"Changed R44b signal {ORDER[i]} {row['id']}")
    inactive = {1: not 26 < row["key"] < 84, 2: row["key"] >= 55, 4: row["v"] >= 32}
    for bit, skip in inactive.items():
        if skip and any(pcm[i] != pcm[i | bit] for i in range(8) if not i & bit):
            raise ValueError(f"Outside treatment region {bit} {row['id']}")
