"""Portable front-end for the frozen A10 experiments. Does not use a working-tree engine."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
SNAP = HERE / "snapshot"
LOCK = json.loads((SNAP / "A10/lock.json").read_text())
PIN = LOCK["git"]
MORE = "zero clock t20 t28 t32 clock28 clock32 sample24 sample32".split()
CORE = "base off clock36 sample36".split()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(w, *cmd):
    print(">", *cmd, flush=True)
    subprocess.run(cmd, cwd=w, check=True)


def py(w, *args):
    run(w, sys.executable, "-X", "utf8", *args)


def files():
    for src in sorted(SNAP.rglob("*")):
        if src.is_file():
            rel = src.relative_to(SNAP).as_posix().removesuffix(".in")
            yield src, rel


def check_sources():
    expected = json.loads((HERE / "snapshot-sha256.json").read_text())
    actual = {rel: digest(src) for src, rel in files()}
    if expected != actual:
        raise ValueError("Historical source snapshot changed")
    for name, h in LOCK["files"].items():
        if not name.endswith((".dll", ".tar")) and actual[name.replace(chr(92), "/")] != h:
            raise ValueError(name)


def prepare(w, root):
    if w.exists():
        raise FileExistsError("Choose a fresh work directory")
    if subprocess.check_output(["git", "-C", root, "rev-parse", PIN + "^{commit}"], text=True).strip() != PIN:
        raise ValueError(PIN)
    w.mkdir(parents=True)
    for src, rel in files():
        dst = w / rel
        dst.parent.mkdir(exist_ok=True)
        if rel == "A10/lock.json":
            dst = w / "A10/original-lock.json"
        shutil.copyfile(src, dst)
    run(w, "git", "-C", root, "archive", "-o", w / "engine.tar", PIN, "engine")
    run(w, "tar", "-xf", "engine.tar")
    # The original helper assumed a specific relative repository depth.
    # Pass the full path only to the derived, local verification helper.
    helper = w / "A10/restore.py"
    adapted = helper.read_text().replace("root=tail.parents[2]", "root=P(" + repr(str(root)) + ")")
    (w / "A10/restore-local.py").write_text(adapted, encoding="utf-8")
    py(w, "A10/restore-local.py", "source-check", "--sources-only")
    # Git apply --check in verify.py historically inspected live source files.
    # Compare regenerated patch text against the pinned sources here instead.
    script = (w / "verify.py").read_text()
    old = next(x for x in script.splitlines() if "subprocess.run(['git'" in x)
    new = """        import build, difflib
        patch = ''.join(''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
            'a/'+path.as_posix(), 'b/'+path.as_posix())) for path,before,after in
            zip((build.f,build.m),(build.fr,build.mr),build.source(v)))
        assert patch==P(v+'.diff').read_text()"""
    (w / "verify-local.py").write_text(script.replace(old,new),encoding="utf-8")
    py(w, "a10.py", "check")
    (w / "prepared.json").write_text(json.dumps({"pin":PIN,"root":str(root),"archive":digest(w / "engine.tar")},indent=2))


def build(w):
    if (w / "A10/lock.json").exists():
        raise FileExistsError("This build is already locked")
    py(w, "build.py", *CORE)
    for v in CORE[1:]:
        if digest(w / (v+".diff")) != digest(SNAP / (v+".diff")):
            raise ValueError(v+" source diff changed")
    run(w, "cmake", "-S", "A10", "-B", "A10/native", "-A", "x64")
    run(w, "cmake", "--build", "A10/native", "--config", "Release", "--parallel", "1")
    py(w, "a10.py", "lock")
    current = json.loads((w / "A10/lock.json").read_text())
    if current["inputs"] != LOCK["inputs"] or current["orders"] != LOCK["orders"]:
        raise ValueError("Input schedule or order mismatch")
    print("New build, historical hashes retained separately in A10/original-lock.json")


def partitions(w):
    if (w / "matrix.jsonl").exists():
        raise FileExistsError("Partition evidence already exists")
    py(w, "build.py", *MORE)
    for group in ("smoke", "matrix", "tiny", "threshold"):
        py(w, "probe.py", group)
    py(w,"count.py","build")
    py(w,"-c","import count; [count.instrument(v) for v in ['clock28','clock32','clock36','sample24','sample32']]; count.write('base')")
    py(w,"idle.py")
    py(w,"idle.py","clock28","clock32","clock36","sample24","sample32")
    py(w,"snapshot.py")
    py(w,"underflow.py")
    py(w,"extra.py","long","onset","single")
    for script in ("alternate","rail","stress","peak"):
        py(w,script+".py")
    choices=["clock32","clock36","sample36"]
    for v in choices:
        py(w,"extended.py",v)
    py(w,"extended.py","compare",*choices)
    py(w,"deviation.py")
    for v in ("sample36","clock36"):
        py(w,"supplement.py",v)
    py(w,"late.py")
    py(w,"summary.py","smoke","matrix","tiny","threshold","long","onset","single","alternate","rail","stress")
    py(w,"verify-local.py")
    py(w,"finalcheck.py")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["sources","prepare","build","partitions","preflight","formal","report"])
    p.add_argument("--root",type=Path,default=HERE.parents[2])
    p.add_argument("--work",type=Path)
    p.add_argument("--cpu",type=int,default=2)
    args=p.parse_args()
    if not __debug__ or sys.flags.optimize:
        raise ValueError("Do not disable Python assertions")
    check_sources()
    if args.action=="sources":
        print("Source hashes agree")
        return
    root=args.root.resolve()
    w=(args.work or root/"artifacts/architecture/tail-replay").resolve()
    if args.action=="prepare":
        prepare(w,root)
        return
    cfg=json.loads((w/"prepared.json").read_text())
    if cfg["pin"]!=PIN or cfg["archive"]!=digest(w/"engine.tar"):
        raise ValueError("Pinned source archive missing or modified")
    for src,rel in files():
        if rel!="A10/lock.json" and digest(src)!=digest(w/rel):
            raise ValueError("Staged file changed: "+rel)
    if args.action=="build":
        build(w)
        return
    if not (w/"A10/lock.json").exists():
        raise RuntimeError("Run build first")
    if args.action=="partitions":
        partitions(w)
    elif args.action in ("preflight","formal"):
        if args.action=="formal":
            ok=json.loads((w/"preflight-ok.json").read_text())
            if ok!={"cpu":args.cpu,"lock":digest(w/"A10/lock.json")}:
                raise ValueError("Preflight must match formal inputs, binaries and CPU")
        py(w,"a10.py","smoke" if args.action=="preflight" else "run","--cpu",str(args.cpu),"--output",args.action)
        if args.action=="preflight":
            (w/"preflight-ok.json").write_text(json.dumps({"cpu":args.cpu,"lock":digest(w/"A10/lock.json")}))
    else:
        cpu=json.loads((w/"preflight-ok.json").read_text())["cpu"]
        py(w,"a10.py","report","--output","formal")
        src=(w/"A10/audit.py").read_text()
        (w/"A10/audit-local.py").write_text(src.replace("M['cpu']==2",f"M['cpu']=={int(cpu)}"),encoding="utf-8")
        py(w,"A10/audit-local.py")


if __name__=="__main__":
    main()
