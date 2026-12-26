"""Recompute R34 screening and all cold/warm statistics without native code."""
import shutil
import subprocess
import sys
from lab_archive import check, main, read


def audit(root, lab, snapshot, index):
    import run
    shutil.copytree(snapshot, lab, dirs_exist_ok=True)
    subprocess.run([sys.executable, "-B", lab / "audit.py"], check=True)
    subprocess.run([sys.executable, "-B", lab / "mock_check.py"], check=True)
    run.HERE = lab / "evidence"
    ready = read(run.HERE / "ready.json")
    check(run.cases == ready["cases"], "cases")
    # The archived ready() also requires the excluded binaries.
    run.ready = lambda: ready["outputs"]
    for name, suite in [("screen", "main"), ("band", "bands")]:
        folder = run.directory(name)
        plan = read(folder / "plan.json")
        check(plan["suite"] == suite and plan["jobs"] == run.schedule(suite, 3401, list(run.labels), 6), suite)
        expected = (folder / "report.json").read_bytes()
        (folder / "report.json").rename(folder / "original.json")
        run.report(name)
        check((folder / "report.json").read_bytes() == expected, name)
        print(name, len(read(folder / "report.json")["data"]), "rows, complete report matches")


if __name__ == "__main__":
    main("axial", "r34", audit)
