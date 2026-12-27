"""Read the pinned R46c listings. Check direct control flow against x64 COFF relocations."""

from collections import defaultdict
from dataclasses import dataclass
from graphlib import TopologicalSorter
import re
import struct


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


@dataclass(frozen=True)
class Ins:
    pc: int
    op: str
    args: str


def parse(text):
    for section in text.split("Disassembly of section "):
        name = re.search(r"^0+ <(\?\?\$render@(.+?)@Key@.+)>:$", section, re.M)
        if not name:
            continue
        key = ".".join({"A@": "0", "0": "1", "1": "2", "2": "3"}[s] for s in name[2].split("$0")[1:])
        code = []
        for line in section[name.end():].splitlines():
            if not line.strip():
                continue
            m = re.fullmatch(r"\s*([0-9a-f]+):\s+(\w+)(.*)", line)
            require(m, ("unparsed", line))
            code.append(Ins(int(m[1], 16), m[2], m[3].split(" <")[0].split("#")[0].strip()))
        require(code and code[0].pc == 0 and all(x.pc < y.pc for x, y in zip(code, code[1:])), key)
        yield key, name[1], code


def objects(data):
    machine, count, _, sym, n, opt, _ = struct.unpack_from("<HHLLLHH", data)
    require(machine == 0x8664 and not opt, "expected x64 COFF object")
    names, sections = {}, {}
    i = 0
    while i < n:
        name, value, sec, _, _, aux = struct.unpack_from("<8sLhHBB", data, sym + i * 18)
        if name[:4] == bytes(4):
            pos = sym + n * 18 + int.from_bytes(name[4:], "little")
            name = data[pos:data.index(0, pos)]
        names[i] = name.rstrip(b"\0").decode("ascii")
        if name.startswith(b"??$render@"):
            require(0 < sec <= count and not value and names[i] not in sections, "bad render symbol")
            sections[names[i]] = sec
        i += aux + 1
    result = {}
    for name, sec in sections.items():
        tag, _, _, size, raw, table, _, num, _, _ = struct.unpack_from("<8sLLLLLLHHL", data, 20 + 40 * (sec - 1))
        require(tag == b".text$mn" and raw + size <= len(data), "bad section")
        reloc = {}
        for j in range(num):
            off, target, kind = struct.unpack_from("<LLH", data, table + 10 * j)
            require(kind == 4 and off not in reloc and off + 4 <= size, "unexpected REL32")
            reloc[off] = names[target].split("@")[0]
        result[name] = data[raw:raw + size], reloc
    return result


def control(code, raw, reloc):
    """Include fallthrough after ABI calls. Resolve only intra-function branches."""
    positions = {ins.pc: i for i, ins in enumerate(code)}
    successors, calls = [], {}
    remaining = dict(reloc)
    for i, ins in enumerate(code):
        end = code[i + 1].pc if i + 1 < len(code) else len(raw)
        require(ins.pc < end <= len(raw), "instruction span")
        edges = set()
        if ins.op.startswith("j"):
            target = int(ins.args, 16)
            width = {2: 1, 5: 4, 6: 4}[end - ins.pc]
            disp = int.from_bytes(raw[end - width:end], "little", signed=True)
            require(target in positions and target == end + disp, "branch target")
            edges.add(positions[target])
        elif ins.op == "callq":
            require(raw[ins.pc:end] == b"\xe8\0\0\0\0" and ins.pc + 1 in remaining, "unresolved call")
            calls[i] = remaining.pop(ins.pc + 1)
        elif "(%rip)" in ins.args:
            require(end - 4 in remaining, "RIP operand")
            remaining.pop(end - 4)
        if ins.op not in ("jmp", "retq"):
            require(i + 1 < len(code), "fallthrough outside function")
            edges.add(i + 1)
        successors.append(edges)
    require(not remaining, "unaccounted relocation")
    return successors, calls


def walk(edges, seeds, blocked=None):
    pending, seen = list(seeds), set()
    while pending:
        i = pending.pop()
        if i != blocked and i not in seen:
            seen.add(i)
            pending.extend(edges[i])
    return seen


def loops(edges):
    """Remove edges to dominating headers and reject any residual cycles."""
    live = walk(edges, [0])
    pred = defaultdict(set)
    for i in live:
        for j in edges[i]:
            pred[j].add(i)
    regions, cut = defaultdict(set), set()
    for latch in sorted(live):
        for head in edges[latch]:
            if head > latch or latch in walk(edges, [0], head):
                continue
            cut.add((latch, head))
            regions[head].update(walk(pred, [latch], head) | {head})
    TopologicalSorter({i: {j for j in pred[i] if (j, i) not in cut} for i in live}).prepare()
    for a in regions.values():
        for b in regions.values():
            require(a.isdisjoint(b) or a <= b or b <= a, "overlapping loops")
    return live, dict(regions)
