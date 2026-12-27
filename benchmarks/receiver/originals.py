"""Read verified local A10 labs, rerunning only Python analysis in a fresh directory."""
import json
import shutil
import subprocess
import sys

from archive import ROOT, digest, verify


def read(path):
    return json.loads(path.read_bytes())


def run(cwd, *command):
    subprocess.run([sys.executable, "-B", "-X", "utf8", *command], cwd=cwd, check=True)


def verify_lab(lab, records, names):
    for key, data in records.items():
        verify(lab / key, digest(data))
    for name in names:
        w = lab / name
        for key, expected in read(w / "identity.json").items():
            verify(lab / key, expected)
        for key, expected in read(w / "A10/lock.json")["files"].items():
            verify(w / key, expected)
        if name == "c1":
            continue
        pre = read(w / "preflight-ok.json")
        for key, filename in [("raw", "raw.jsonl"), ("meta", "run.json"), ("overhead", "overhead.json")]:
            if key in pre:
                verify(w / "A10/preflight" / filename, pre[key])
        verify(w / ("validated.json" if name == "r1" else "selection.json"), pre.get("lock") or pre["selection"])
        assert pre["cpu"] == read(w / "A10/formal/run.json")["cpu"]
        for key, expected in read(w / "result.json")["files"].items():
            verify(w / "A10/formal" / key, expected)
    # Recheck waveform logs, original executable identities and predeclared
    # selection without passing any action to a timing CLI.
    if names == ["r1"]:
        run(lab, "-c", """import timing as t, precision
w=t.L/'r1'
assert t.validate(w)==t.read(w/'validated.json')
assert precision.run()==t.read(w/'precision.json')
for stage, n in [('preflight',16),('formal',2560)]:
    t.checkhashes(w/'A10'/stage/'raw.jsonl',n)""")
    else:
        run(lab, "-c", """import timing as t
assert t.validation(t.L/'c1',False)==t.read(t.L/'c1/validated.json')
w=t.L/'d1'
refs, hashes=t.gate(w)
assert hashes==t.read(w/'selection.json')
for stage, n in [('preflight',16),('formal',2560)]:
    t.verify_hashes(w/'A10'/stage/'raw.jsonl',n,refs)""")


def adapt(src, dst, replacements):
    text = src.read_text(encoding="utf8")
    for old, new in replacements.items():
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    with dst.open("x", encoding="utf8") as f:
        f.write(text)


def recount(w, scratch):
    lab = w.parent
    out = scratch / ("report-" + w.name)
    f = out / "A10/formal"
    f.mkdir(parents=True)
    (out / "A10/preflight").mkdir()
    # Keep large traces and all native files in place. Redirect only reads to
    # those files. All output paths remain under the new scratch directory.
    for rel in ["probe.py", "result.json", "A10/inputs.json", "A10/lock.json",
                "A10/preflight/overhead.json", "A10/preflight/run.json",
                "A10/formal/run.json", "A10/formal/overhead.json"]:
        shutil.copyfile(w / rel, out / rel)
    raw = repr(str(w / "A10/formal/raw.jsonl"))
    adapt(w / "a10.py", out / "a10.py", {"(folder/'raw.jsonl').read_text()": f"P({raw}).read_text()"})
    run(out, "a10.py", "report", "--output", "formal")
    audit = "audit-phase.py" if w.name == "r1" else "audit-local.py"
    adapt(w / "A10" / audit, out / "A10" / audit, {
        "digest(D.parent/name)": f"digest(Path({str(w)!r})/name)",
        "(F/'raw.jsonl').open()": f"Path({raw}).open()",
    })
    run(out, "A10/" + audit)
    for key, expected in read(w / "result.json")["files"].items():
        verify((w / "A10/formal" if key == "raw.jsonl" else f) / key, expected)
    # Keep verify(w) pointed at the original lab. Use the new report for all
    # downstream statistics, and read the original trace only for its hash/data.
    for script, prefix in [("compare", "paired"), ("summary", "idle24")]:
        if script == "summary" and w.name == "r1":
            continue
        base = "d" if script == "compare" else "f"
        substitutions = {"verify(w)": f"verify(w)\nfrom pathlib import Path\nw=Path({str(out)!r})"}
        var = "name" if script == "compare" else "path"
        substitutions[f"digest({base}/{var})"] = (
            f"digest(Path({raw}) if {var}=='raw.jsonl' else {base}/{var})")
        if script == "compare":
            substitutions["(d/'raw.jsonl').open()"] = f"Path({raw}).open()"
            substitutions["digest(d/'raw.jsonl')"] = f"digest(Path({raw}))"
        target = out / (script + ".py")
        adapt(lab / target.name, target, substitutions)
        run(lab, "-c", "import runpy,sys; runpy.run_path(sys.argv.pop(1))", target, w.name)
        for suffix in [".csv", ".json"]:
            name = prefix + suffix
            assert (out / name).read_bytes() == (w / name).read_bytes(), name
    print(w.name, "complete formal and paired reports match byte for byte", flush=True)


def replay(b, cd, scratch):
    parent = ROOT / "artifacts/architecture"
    lab_b = parent / "receiver-phase/lab"
    lab_cd = parent / "receiver-c"
    verify_lab(lab_b, b, ["r1"])
    verify_lab(lab_cd, cd, ["c1", "d1"])
    recount(lab_b / "r1", scratch)
    recount(lab_cd / "d1", scratch)
