"""R53d/e. Test a physical transfer against the parent at matched event positions."""

import argparse
import secrets
from pathlib import Path

from research.experiments.listening import performances

from . import model

HERE = Path(__file__).resolve().parent
MODES = {"B": ("R53d", 63), "C": ("R53e", 65)}
GROUPS = (
    ("last", -1.05, [f"MAPS_ISOL_RE_{c}_ENSTDkCl" for c in ("F_S1_M21", "M_S0_M63", "P_S0_M54", "P_S1_M72")]),
    ("held", 0.25, [f"MAPS_ISOL_NO_{c}_ENSTDkCl" for c in ("F_S0_M57", "M_S1_M54", "P_S0_M45", "M_S0_M60")]),
    (
        "first",
        -0.04,
        [
            f"MAPS_RAND_{c}_ENSTDkCl"
            for c in (
                "P2_M21-108_I32-96_S0_n12",
                "P3_M36-95_I32-96_S1_n4",
                "P4_M36-95_I60-68_S1_n44",
                "P7_M21-108_I32-96_S0_n18",
            )
        ],
    ),
)


if __name__ == "__main__":
    q = argparse.ArgumentParser()
    q.add_argument("mode", choices=MODES)
    q.add_argument("root", type=Path)
    q.add_argument("out", type=Path)
    q.add_argument("--seed", type=int)
    z = q.parse_args()
    study, index = MODES[z.mode]
    performances.prepare(
        z.root,
        z.out,
        z.seed if z.seed is not None else secrets.randbits(128),
        model.SUITE,
        "wire",
        z.mode,
        study,
        index,
        GROUPS,
        (__file__, model.__file__, HERE / "listen.md"),
    )
