"""Recompute R39 reports and the independent timing review without native code."""
import subprocess
import lzma
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "axial"))
from lab_archive import check, main, read, verify


def review(lab, sums):
    # Replay the original timing code, omitting executable and COFF inspections.
    script = lab / "review/check.py"
    text = script.read_text(encoding="utf8")
    code = text[:text.index("for build in ready")] + text[text.index("def metrics("):text.index("# ソース")]
    for build in read(lab / "ready.json")["builds"].values():
        key = "artifacts/rd07/r39/bench/obj/Release/" + build["file"]
        check(sums[key] == build["sha256"], key)
    timing = lab.parent / "r39-review/timing.py"
    timing.parent.mkdir()
    timing.write_text(code, encoding="utf8")
    output = subprocess.check_output([sys.executable, "-B", timing], text=True)
    expected = (lab / "review/result.txt").read_text(encoding="utf8").splitlines()
    check(expected[-3].startswith("base SSE2 AVX2 bytes") and output.splitlines() == expected[:-3],
          "review/result.txt")
    print("Independent review matches (timing only)")


def audit(root, lab, snapshot, index):
    import formal
    shutil.copytree(snapshot, lab, dirs_exist_ok=True)
    shutil.copyfile(lab / "RESULTS.md", root / "RESULTS.md")
    shutil.copyfile(lab / "audit_portable.py", root / "audit.py")
    for path in lab.glob("trial-*/raw.bin.xz"):
        with lzma.open(path) as source, path.with_suffix("").open("xb") as target:
            shutil.copyfileobj(source, target)
    sums = read(lab / "SHA256.json")
    ready = read(lab / "ready.json")
    for name, expected in sums.items():
        if name in index["excluded"]:
            check(ready["inputs"][name] == expected, name)
        else:
            verify(root / name, expected)
    for name, expected in ready["inputs"].items():
        if name in sums:
            check(sums[name] == expected, name)
        else:
            check(Path(name).suffix in {".obj", ".exe", ".lib"}, name)
    for name in formal.cases:
        check(formal.encoded(name) == formal.score(name).read_bytes(), name)
    for stage, seed in [("screen", 3901), ("shared", 3919)]:
        folder = lab / ("trial-" + stage)
        plan = read(folder / "plan.json")
        check((plan["stage"], plan["seed"]) == (stage, seed), stage)
        check(plan["cases"] == {k: list(v) for k, v in formal.cases.items()}, stage)
        expected = (folder / "report.json").read_bytes()
        (folder / "report.json").rename(folder / "original.json")
        formal.report(folder)
        check((folder / "report.json").read_bytes() == expected, stage)
        print(stage, len(plan["jobs"]), "pairs, complete report matches")
    subprocess.run([sys.executable, "-B", lab / "test_lab.py"], check=True)
    review(lab, sums)


if __name__ == "__main__":
    main("sse", "r39", audit)
