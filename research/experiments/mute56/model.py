"""R56b. Remove radiated action paths together, keep mechanical control intact."""

from pathlib import Path

from research.experiments.sources54 import model as sources

FILE = sources.FILE
SUITE = sources.Suite(
    "R56b",
    sources.PARENT,
    (
        ("control", ()),
        (
            "mute",
            (
                sources.Edit(FILE, sources.LINE, "(void)path; auto z = field.project(drive, {}, params);"),
                sources.Edit(FILE, sources.NEAR, ""),
            ),
        ),
    ),
    (Path(__file__), Path(__file__).with_name("plan.md"), Path(sources.__file__)),
)
