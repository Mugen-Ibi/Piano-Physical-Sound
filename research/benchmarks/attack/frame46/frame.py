"""Fail-closed recognizer for the specific Win64 frames in R46c."""

from dataclasses import dataclass
import re

from listing import require

MEM = re.compile(r"(-?0x[0-9a-f]+)?\(%(rbp|rsp)(,%\w+,4)?\)")
FRAME_REG = re.compile(r"%(?:[re]?[sb]p|[sb]pl)\b")


@dataclass(frozen=True)
class Frame:
    allocation: int
    pushed: int
    saved_xmm: int
    start: int
    end: int

    def bounds(self, offset, width):
        # RSP after push/sub is 16-aligned. RBP = floor32(RSP + 96).
        # Test both possible alignments. Exclude the lower 64 bytes used for calls.
        low, high = 80 + offset, 96 + offset + width
        return low, high, 64 <= low and high <= self.allocation - 16 * self.saved_xmm


def recognize(code, edges):
    body = [(x.op, x.args) for x in code]
    require(body[:2] == [("movq", "%rsp, %rax"), ("movq", "%rbx, 0x20(%rax)")], "entry alias")
    pushed = []
    i = 2
    while body[i][0] == "pushq":
        pushed.append(body[i][1])
        i += 1
    require(pushed in [["%rbp", "%rsi", "%rdi"] + middle + ["%r14", "%r15"]
                       for middle in ([], ["%r12", "%r13"])], "push set")
    push_bytes = 8 * len(pushed)
    m = re.fullmatch(r"\$(0x[0-9a-f]+), %rsp", body[i][1])
    require(body[i][0] == "subq" and m, "allocation")
    allocation = int(m[1], 16)
    require((8 - push_bytes - allocation) % 16 == 0, "Win64 alignment")
    i += 1
    restored = []
    while body[i][0] == "vmovaps":
        register = f"%xmm{6 + len(restored)}"
        distance = 16 * (len(restored) + 1)
        require(body[i][1] == f"{register}, -{push_bytes + distance:#x}(%rax)", "XMM save")
        restored.append(("vmovaps", f"-{distance:#x}(%r11), {register}"))
        i += 1
    require(0 < len(restored) <= 10, "nonvolatile set")
    require(body[i:i+2] == [("leaq", "0x60(%rsp), %rbp"), ("andq", "$-0x20, %rbp")], "RBP origin")
    start = i + 2
    tail = [
        ("leaq", f"{allocation:#x}(%rsp), %r11"),
        ("movq", f"{push_bytes + 32:#x}(%r11), %rbx"),
        *restored,
        ("movq", "%r11, %rsp"),
        *(("popq", r) for r in reversed(pushed)),
        ("retq", ""),
    ]
    end = len(code) - len(tail)
    require(body[end:] == tail and end > start, "unbalanced epilogue")
    for i in range(start, end):
        op, args = body[i]
        require(op not in ("pushq", "popq", "retq"), "stack change")
        if FRAME_REG.search(MEM.sub("", args)):
            require((op, args) in [("xorq", "%rsp, %rax"), ("xorq", "%rsp, %rcx")], "frame redefinition")
        require(all(start <= j <= end for j in edges[i]), "branch into prologue or epilogue")
    return Frame(allocation, push_bytes, len(restored), start, end)


def access(ins, frame):
    m = MEM.search(ins.args)
    if not m:
        return None
    offset, base, index = int(m[1] or "0", 16), m[2], m[3]
    store = ins.args.endswith(m[0])
    vector = bool(re.search(r"%[xyz]mm\d+", ins.args))
    widths = {"movq": 8, "movl": 4, "vmovss": 4, "leaq": 0}
    if ins.op in ("vmovups", "vaddps", "vmulps"):
        require(vector and "%zmm" not in ins.args, "vector width")
        width = 32 if "%ymm" in ins.args else 16
    else:
        require(ins.op in widths, ("unhandled memory operation", ins))
        width = widths[ins.op]
    row = dict(pc=hex(ins.pc), op=ins.op, args=ins.args, base=base, offset=offset,
               vector=vector, width=width, mode="address" if not width else "write" if store else "read")
    if index:
        require(base == "rbp" and store and width == 4, "indexed operand")
        return dict(**row, kind="indexed_unknown")
    if base == "rsp":
        entry = offset - frame.allocation - frame.pushed
        require(not vector and width in (4, 8), "unexpected RSP form")
        if not store and entry in (40, 48, 56, 64) and width == 8:
            return dict(**row, kind="caller_input", entry_offset=entry)
        require(store and 32 <= offset and offset + width <= 64, "outgoing slot")
        return dict(**row, kind="outgoing")
    low, high, local = frame.bounds(offset, width)
    require(local, ("outside verified local interval", ins))
    return dict(**row, kind="local" if width else "address", rsp_min=low, rsp_end_max=high)
