"""R41n. Dedicated full-engine tests of R41d local, using R39q's measurements unchanged."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import capacity_study as trial

ROOT = trial.ROOT
PLAN = ROOT / "docs/rd07/sustain-plan.md"
SEEDS = {"cold": 41131, "short": 41133, "long": 41135}
SOURCE = HERE / "source.py"


def contract(commit):
    # The old R41 and A03 drivers both have a module named build.py.
    # Use independent interpreters for source selection and the capacity harness.
    return json.loads(
        subprocess.check_output([sys.executable, "-B", "-X", "utf8", SOURCE, "verify", commit], cwd=ROOT)
    )


STUDY = trial.Study("R41n", (SOURCE, PLAN, Path(__file__).resolve()), contract, SEEDS)

if __name__ == "__main__":
    trial.main(STUDY, __doc__)
