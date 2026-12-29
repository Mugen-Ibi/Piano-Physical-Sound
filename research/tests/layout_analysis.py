"""Exercise old and new source paths without depending on a checkout's current HEAD."""

import os
from pathlib import Path
from subprocess import check_output
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from research.framework import provenance, regression, source_bytes, variant


class ResearchLayout(TestCase):
    def setUp(self):
        self.enterContext(mock.patch.dict(os.environ))
        for key in list(os.environ):
            if key.startswith("GIT_"):
                del os.environ[key]
        self.root = Path(self.enterContext(TemporaryDirectory()))
        for module in (source_bytes, provenance, variant):
            self.enterContext(mock.patch.object(module, "ROOT", self.root))
        self.git("init", "-q", "--object-format=sha1")
        for name in ("CMakeLists.txt", "applications/app.cpp", "engine/piano.cpp",
                     "docs/model.md", "research/run.py", "tests/repertoire.py", "examples/demo.piano"):
            self.write(name)

    def git(self, *args):
        return check_output(["git", "-c", "core.autocrlf=false", *args], cwd=self.root, text=True).strip()

    def write(self, name):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(b"record\n")

    def snapshot(self):
        self.git("add", ".")
        return self.git("write-tree")

    def test_old_and_new_paths_follow_the_recorded_tree(self):
        legacy = ("tools/moonlight_audit.py", "tools/field.py", "benchmarks/run.py", "measurements/trace.py")
        current = ("tests/moonlight_audit.py", "research/tools/field.py",
                   "research/benchmarks/run.py", "research/measurements/trace.py")
        for name in legacy:
            self.write(name)
        before = self.snapshot()
        for old, new in zip(legacy, current, strict=True):
            dest = self.root / new
            dest.parent.mkdir(exist_ok=True, parents=True)
            (self.root / old).rename(dest)
        after = self.snapshot()
        for revision, names in ((before, legacy), (after, current)):
            files = source_bytes.tree(revision)
            self.assertTrue(set(names[:3]) <= files.keys())
            self.assertNotIn(names[3], files)
            inputs = regression.regression_inputs(revision)
            paths = self.git("ls-tree", "-r", "--name-only", revision, "--", *inputs).splitlines()
            self.assertIn(names[0], paths)
            self.assertFalse(set(names[1:]) & set(paths))

    def test_source_inventory_excludes_measurement_snapshots(self):
        for name in ("tools/probe.py", "benchmarks/clock.cpp", "measurements/snapshot/check.py"):
            self.write("research/" + name)
        files = provenance.source_identity()["files"]
        self.assertIn("research/tools/probe.py", files)
        self.assertIn("research/benchmarks/clock.cpp", files)
        self.assertNotIn("research/measurements/snapshot/check.py", files)
