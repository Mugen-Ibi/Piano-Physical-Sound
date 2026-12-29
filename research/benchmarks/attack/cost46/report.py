"""Check bins and distinguish source events from machine instructions."""
from collections import Counter
import csv
import re
import subprocess

from check import OUT, destination


def require(test, detail):
    if not test:
        raise ValueError(detail)


def workload():
    lines = (OUT / "result.txt").read_text(encoding="utf8").splitlines()
    require(len(lines) == 18, lines)
    require(lines[0] == "repeat checked=552970560", lines[0])
    for rate, line in zip((96000, 88200, 48000, 44100), lines[14:], strict=True):
        n = (2080 * 2 + 64 * (16 + 9 + 96)) * 96 + 3 * 88
        require(line == f"edges rate={rate} checked={n}", line)
    for name in ("address", "split"):
        check = (OUT / f"{name}.txt").read_text(encoding="utf8").splitlines()
        require(check == lines[:1] + lines[14:], name)
    groups = {}
    for row in csv.DictReader(lines[1:14]):
        counts = Counter({k: int(v) for k, v in row.items()})
        key = tuple(counts.pop(k) for k in ("epoch", "post", "wires"))
        require(key not in groups, key)
        groups[key] = counts
        e, _, s = key
        require(counts["samples"] == (119 if e else 1) * (8, 12, 68)[s-1] * 64, row)
        require(counts["predicted"] == counts["capture"] + counts["ongoing"], row)
        require(counts["impacts"] == counts["open"] + counts["blow"] + counts["general"], row)
        require(counts["impacts"] <= counts["samples"] <= counts["modes"], row)
        require(counts["positive"] <= counts["impacts"] <= counts["predicted"] <= counts["modes"], row)
        require(counts["positive"] <= counts["iterations"] <= counts["impacts"] * 7, row)
        require(not any(counts[k] for k in ("tracked", "weighted", "general")), row)
        require(0 <= counts["blowCapture"] <= counts["blowPredicted"] <= counts["predicted"], row)
        require(s == 3 or not counts["blow"], row)
    for d in (1, 2):
        for epochs in ((0,), (1,), (0, 1)):
            total = sum((groups[e, d, s] for e in epochs for s in (1, 2, 3)), Counter())
            print("post", d, "epochs", epochs, dict(total))
    return groups


def sections(obj):
    asm = subprocess.check_output(["llvm-objdump", "-d", "--no-show-raw-insn", obj + ".obj"],
                                  cwd=OUT, text=True)
    rows = {}
    helper = 0
    for section in asm.split("Disassembly of section "):
        if "<?updateTint@Key@" in section:
            helper += len(re.findall(r"^\s*[0-9a-f]+:\s+[a-z0-9]+", section, re.M))
        name = re.search(r"<\?\?\$render@(.+?)@Key@", section)
        if not name:
            continue
        key = tuple({"A@": 0, "0": 1, "1": 2, "2": 3}[t]
                    for t in name[1].split("$0")[1:])
        rows[key] = [(int(offset, 16), op, args.split(" <")[0].split("#")[0].strip())
                     for offset, op, args in re.findall(r"^\s*([0-9a-f]+):[ \t]+([a-z0-9]+)(.*)$",
                                                        section, re.M)]
    require(len(rows) == (24 if obj in ("Plain", "Both", "Lean") else 18), (obj, rows.keys()))
    require(bool(helper) == (obj == "Split"), (obj, helper))
    return rows, helper


def loops(rows):
    positions = {offset: i for i, (offset, _, _) in enumerate(rows)}
    found = []
    for i, (offset, op, args) in enumerate(rows):
        if op not in ("jl", "jb", "jne", "jg") or int(args, 16) >= offset:
            continue
        block = rows[positions[int(args, 16)]:i+1]
        if not any(op == "vmulps" and "%ymm" in arg for _, op, arg in block):
            continue
        found.append(block)
        if len(found) == 2:
            return found
    raise ValueError("missing loop")


def path(body, capture):
    positions = {offset: i for i, (offset, _, _) in enumerate(body)}
    result = []
    i = 0
    while i < len(body):
        offset, op, args = body[i]
        result.append((op, args))
        if op.startswith("j") and i != len(body)-1:
            _, before, operand = body[i-1]
            require((op == "je" and any(m == "cmpb" and "0xf4(" in a for m, a in result[-6:])) or
                    (op == "jge" and before == "cmpl" and "0x410(" in operand), (offset, op, result[-6:]))
            if op == "je" or not capture:
                i = positions[int(args, 16)]
                continue
        i += 1
    return result


def weight(groups, sizes, post):
    # Predictions use one loop. Contact-mode updates use one of two paths
    # depending on whether they also capture the axial input.
    n = 0
    for (e, d, s), row in groups.items():
        if d != post:
            continue
        for loss in (1, 2):
            m, c = row["blowPredicted"], row["blowCapture"]
            if loss == 2:
                m, c = row["predicted"] - m, row["capture"] - c
            require(0 <= c <= m, row)
            if m:
                p, a, b = sizes[s, loss]
                n += m * p + (m - c) * a + c * b
    return n


def setup_size(fn, step):
    # From the join after pendingAxial handling to the first update iteration.
    # Every observed course has a nonempty mode array and tracking == false.
    before = fn[:fn.index(step[0])]
    start, = [i+1 for i, (_, op, arg) in enumerate(before) if op == "movl" and arg == "$0x0, (%rbx)"]
    positions = {offset: i for i, (offset, _, _) in enumerate(before)}
    n = 0
    i = start
    while i < len(before):
        offset, op, arg = before[i]
        n += 1
        if op == "je":
            require(any(m == "cmpb" and "0xf4(" in a for _, m, a in before[i-6:i]), (op, arg))
            i = positions[int(arg, 16)]
            continue
        if op.startswith("j"):
            require(op == "jge" and before[i-1][1] == "cmpl" and "0x4(" in before[i-1][2], (offset, op))
        require(op != "callq", op)
        i += 1
    return n


def instructions(groups):
    totals = {}
    for obj in ("strings", "Direct", "Plain", "Both", "Cursor", "Lean", "Split"):
        rows, helper = sections(obj)
        print(obj, "all render static", sum(map(len, rows.values())), "helper", helper)
        tag = 3 if obj in ("Plain", "Both", "Lean") else 2
        sizes = {}
        setup = {}
        for s, loss in ((1, 2), (2, 2), (3, 2), (3, 1)):
            fn = rows[s, loss, tag]
            pred, step = loops(fn)
            parts = (path(pred, False), path(step, False), path(step, True))
            counts = [Counter(op for op, _ in part) for part in parts]
            require(counts[0]["vmulps"] == 2*s + 4 and counts[0]["vaddps"] == 2*s + 2, counts)
            require(counts[1]["jge"] == counts[2]["jge"] == 1 and len(parts[1]) < len(parts[2]), counts)
            require(counts[1]["je"] == counts[2]["je"] == int(obj in ("strings", "Direct", "Cursor")), counts)
            require(not any("fmadd" in op or "fmsub" in op for m in counts for op in m), counts)
            sizes[s, loss] = tuple(map(len, parts))
            if obj in ("strings", "Split"):
                setup[s, loss] = setup_size(fn, step)
            print(s, loss, "fn", len(fn), "loop", [len(p) for p in parts],
                  "vaddps", [m["vaddps"] for m in counts], "imulq", [m["imulq"] for m in counts],
                  "stack", [sum("%rbp" in arg or "%rsp" in arg for _, arg in p) for p in parts])
        weighted = [weight(groups, sizes, post) for post in (1, 2)]
        print("weighted loop instructions", weighted)
        if setup:
            cost = [
                sum(row["open"] * setup[s, 2] + row["blow"] * setup.get((s, 1), 0)
                    for (_, d, s), row in groups.items() if d == post) for post in (1, 2)]
            print("update setup", setup, "weighted", cost)
            totals[obj] = [x+y for x, y in zip(weighted, cost, strict=True)]
    for i, (base, split) in enumerate(zip(totals["strings"], totals["Split"], strict=True), 1):
        print(f"post{i} loops and update setup {base} -> {split} ({100*(split/base-1):.2f}%)")


def trace():
    check = (OUT / "trace.txt").read_text(encoding="utf8").splitlines()
    require(check[:4] == (OUT / "result.txt").read_text(encoding="utf8").splitlines()[14:], check)
    summary = dict((k, int(v)) for k, v in re.findall(r"(\w+)=(\d+)", check[4]))
    require(0 < summary["unloaded"] < summary["tracked"] <= summary["groups"] and
            summary["tracked"] + summary["fallback"] <= summary["contacts"], summary)
    print("trace", summary)


if __name__ == "__main__":
    OUT = destination(required=False)
    instructions(workload())
    trace()
