"""Isolated C ABI builds with a frozen reference and an ordered set of source changes."""

from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from . import provenance as p
from . import variant


@dataclass(frozen=True)
class Suite:
    study: str
    source: str
    treatments: tuple[tuple[str, tuple[variant.Edit, ...]], ...]
    files: tuple[Path, ...]

    def __post_init__(self):
        names = self.names
        if (
            not re.fullmatch("[0-9a-f]{40}", self.source)
            or not self.files
            or not names
            or self.treatments[0] != ("control", ())
            or len({n.lower() for n in names}) != len(names)
            or any(not re.fullmatch("[a-zA-Z][a-zA-Z0-9_-]{0,47}", n) for n in names)
            or len({edits for _, edits in self.treatments}) != len(names)
        ):
            raise ValueError(
                "Need a fixed revision, unique names, distinct edits, and an unedited control first"
            )

    @property
    def names(self):
        return tuple(n for n, _ in self.treatments)

    def edits(self, name):
        return dict(self.treatments)[name]

    def design(self, name):
        return {
            "id": self.study,
            "source": self.source,
            "name": name,
            "dependencies": {
                Path(f).resolve().relative_to(p.ROOT).as_posix(): p.digest(f)
                for f in (p.__file__, variant.__file__, __file__, *self.files)
            },
            "changes": list(map(asdict, self.edits(name))),
        }

    def build(self, root, name, jobs):
        design = self.design(name)
        folder = root / name
        variant.build(folder, self.source, self.edits(name), jobs=jobs)
        if self.design(name) != design:
            raise ValueError("Changed design during build")
        p.write_new(folder / "model.json", design)
        return self.inspect(root, name)[1]["engine"]

    def inspect(self, root, name):
        design = self.design(name)
        folder = root / name
        library = variant.verify(folder)
        start = json.loads((folder / "start.json").read_bytes())
        if (
            json.loads((folder / "model.json").read_bytes()) != design
            or start["source"]["commit"] != self.source
            or start["changes"] != design["changes"]
        ):
            raise ValueError(f"Changed treatment {name}")
        return library, {
            "model": design,
            "source": start["source"],
            "commands": start["commands"],
            "patch": start["patch_sha256"],
            "finish": p.digest(folder / "finish.json"),
            "engine": p.digest(library),
        }

    def instruments(self, root):
        files, tags = {}, {}
        for n in self.names:
            files[n], tags[n] = self.inspect(root, n)
        return files, tags

    def build_all(self, root, jobs=2, parallel=2):
        root.mkdir(parents=True)
        with ThreadPoolExecutor(parallel) as pool:
            for n, sha in zip(
                self.names, pool.map(lambda n: self.build(root, n, jobs), self.names), strict=True
            ):
                print(n, sha, flush=True)
        self.instruments(root)
