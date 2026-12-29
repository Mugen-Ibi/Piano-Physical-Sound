"""R46d. Reconcile static sites without executing any R46c binary."""
from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path

from frame import access, recognize
from listing import control, loops, objects, parse, require, walk

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
INPUT = ROOT / "artifacts/rd07/register46/c2"
OUTPUT = ROOT / "artifacts/rd07/frame46"
STATIC = "24a542ee839c22d95a2768d49f364168d9fcffe77ff19cd3363966d0273e47a2"
UNIFORM = ("1.2.2", "2.2.2", "3.2.2", "3.1.2")
NAMES = ("base", "vl", "local", "localvl")


def checked(path, digest):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, f"changed input {path}")
    return data


def contact_sites(code, edges, calls, refs):
    first = next(iter(calls))
    common = ["?mixBlock", "__security_check_cookie"]
    attack = ["??$solveContact", "??$reach", "?strike"]
    require(list(calls.values()) in (common, attack + common), "unexpected calls")
    if calls[first] != attack[0]:
        return set()
    for i, arg in [(first - 3, "%rdx"), (first - 2, "%rcx")]:
        require(refs[i]["kind"] == "address" and code[i].args.endswith(", " + arg), "contact address")
    require(code[first - 1].op == "vzeroupper", "contact setup")
    base = refs[first - 2]["offset"]
    stores = {i for i, r in refs.items() if i < first and r["kind"] == "local"
              and r["vector"] and base <= r["offset"] < base + 28}
    require(sorted(refs[i]["offset"] - base for i in stores) == list(range(0, 28, 4)), "contact fields")
    require(all(refs[i]["mode"] == "write" and refs[i]["width"] == 4 for i in stores), "contact stores")
    require(all(edges[i] == {i + 1} for i in range(min(stores), first))
            and first not in walk(edges, [0], min(stores)), "contact initialization")
    return stores


def annotate(refs, regions, calls, contact, edges):
    indexed = {i for i, x in refs.items() if x["kind"] == "indexed_unknown" and x["vector"]}
    main, = [reg for reg in regions.values() if reg & indexed]
    require(indexed and indexed <= main and contact <= main, "indexed output loop")
    address = [r["offset"] for r in refs.values() if r["kind"] == "address"]
    totals = Counter()
    for i, r in refs.items():
        containing = [head for head, reg in regions.items() if i in reg]
        if i in main:
            phase = "inner" if len(containing) > 1 else "outer"
        elif containing:
            phase = "other_loop"
        else:
            phase = "acyclic"
        r.update(phase=phase, contact=i in contact)
        if not r["vector"]:
            totals[r["kind"] + "_nonvector"] += 1
            continue
        totals["vector_" + r["base"]] += 1
        if r["kind"] != "local":
            totals[r["kind"]] += 1
            continue
        totals["fixed"] += 1
        totals[phase] += 1
        if phase == "acyclic":
            require(r["mode"] == "write" and walk(edges, [i]) & main, "not a setup store")
        if containing:
            totals["loop"] += 1
            totals["loop_" + r["mode"]] += 1
            if i in contact:
                totals["loop_contact"] += 1
            else:
                totals["loop_ex_contact"] += 1
        if phase != "inner":
            continue
        totals["inner_" + r["mode"]] += 1
        inner = min((regions[h] for h in containing), key=len)
        require(not inner.intersection(calls), "call in inner loop")
        if r["width"] != 32:
            continue
        totals["inner_ymm"] += 1
        opposite = [other["pc"] for j, other in refs.items()
                    if j in inner and other["kind"] == "local" and other["width"] == 32
                    and other["offset"] == r["offset"] and other["mode"] != r["mode"]]
        r["opposite_sites"] = opposite
        if opposite:
            totals["inner_paired"] += 1
            if not any(r["offset"] <= off < r["offset"] + 32 for off in address):
                totals["inner_paired_no_lea_base"] += 1
    return totals


def analyze(code, obj, previous):
    edges, calls = control(code, *obj)
    live, regions = loops(edges)
    require(len(live) == len(code), "unreachable instruction")
    frame = recognize(code, edges)
    refs = {i: r for i in range(frame.start, frame.end) if (r := access(code[i], frame))}
    contact = contact_sites(code, edges, calls, refs)
    counts = annotate(refs, regions, calls, contact, edges)
    counts.update(ins=len(code), calls=len(calls), save_restore=2 * frame.saved_xmm)
    for key in ("ins", "calls", "vector_rbp", "vector_stack", "stack"):
        value = counts[{"vector_stack": "vector_rsp"}.get(key, key)]
        if key == "stack":
            value = counts["caller_input_nonvector"] + counts["outgoing_nonvector"]
        require(value == previous[key], ("R46c count mismatch", key, value))
    return dict(counts=counts, frame=asdict(frame), refs=list(refs.values()),
                calls={hex(code[i].pc): v for i, v in calls.items()},
                loops={hex(code[h].pc): len(reg) for h, reg in regions.items()})


def aggregate(paths, keys):
    return sum((paths[k]["counts"] for k in keys), Counter())


def measure():
    prior = json.loads(checked(INPUT / "static.json", STATIC))
    require(set(prior["programs"]) == set(NAMES), "program coverage")
    require(not any(x["register_hypothesis"] for x in prior["comparisons"].values()), "R46c changed")
    programs = {}
    for name in NAMES:
        old = prior["programs"][name]
        path, = (INPUT / (name + ".dir") / "Release").glob("*.obj")
        obj = objects(checked(path, old["object"]))
        asm = checked(INPUT / (name + ".asm"), old["listing"]).decode("utf8")
        paths = {}
        for key, symbol, code in parse(asm):
            require(key not in paths, "duplicate path")
            paths[key] = analyze(code, obj.pop(symbol), old["by_path"][key])
        require(not obj and len(paths) == 18 and paths.keys() == old["by_path"].keys(), "method coverage")
        programs[name] = dict(paths=paths, uniform=aggregate(paths, UNIFORM), all=aggregate(paths, paths))
    return dict(static=STATIC, plan=sha256((HERE / "plan.md").read_bytes()).hexdigest(),
                R46c="hold", programs=programs)


if __name__ == "__main__":
    result = measure()
    data = (json.dumps(result, sort_keys=True, indent=2) + "\n").encode()
    OUTPUT.mkdir(parents=True, exist_ok=True)
    report = OUTPUT / "summary.json"
    if not report.exists():
        with report.open("xb") as stream:
            stream.write(data)
    require(data == report.read_bytes(), "summary changed")
    for name, program in result["programs"].items():
        print(name, dict(program["uniform"]))
    print("R46c hold", sha256(data).hexdigest())
