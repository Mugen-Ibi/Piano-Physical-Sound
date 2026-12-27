"""R51d/e. Compare only tracks whose cut points agree before and after approach."""

import argparse
import secrets
from pathlib import Path

from research.experiments.transfer50 import listen as pair

HERE = Path(__file__).resolve().parent
FIRST = ("P_S0_M54", "P_S0_M69", "P_S0_M84", "P_S1_M63", "P_S1_M72", "F_S1_M75")
LAST = ("F_S0_M84", "P_S0_M93", "P_S0_M96", "F_S1_M66", "M_S1_M93", "M_S1_M96")
IDS = {"B": ("R51d", 33), "C": ("R51e", 35)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("mode", choices=IDS)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seed", type=int)
    a = parser.parse_args()
    study, index = IDS[a.mode]
    pair.setup(
        a.root,
        a.out,
        a.mode,
        a.seed if a.seed is not None else secrets.randbits(128),
        candidate="ballistic",
        study=study,
        index=index,
        first=FIRST,
        last=LAST,
        dependencies=(__file__, HERE / "listen.md", HERE / "model.py"),
    )
