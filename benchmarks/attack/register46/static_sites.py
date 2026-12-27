"""Static counts, including spill proxies. Do not translate instruction sites into a runtime estimate."""

import re

UNIFORM = ("1.2.2", "2.2.2", "3.2.2", "3.1.2")
HIGH = re.compile(r"%[xyz]mm(?:1[6-9]|2[0-9]|3[01])\b")
VECTOR = re.compile(r"%[xyz]mm\d+\b")
STACK = re.compile(r"\([^)]*%rsp\b[^)]*\)")
FRAME = re.compile(r"\([^)]*%rbp\b[^)]*\)")
MNEMONIC = re.compile(r"^\s*([0-9a-f]+):[ \t]+([a-z0-9]+)(.*)$", re.MULTILINE)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def counts(code):
    def yes(predicate):
        return sum(bool(predicate(op, arg)) for op, arg in code)

    return {
        "ins": len(code),
        "calls": yes(lambda op, arg: op.startswith("call")),
        "stack": yes(lambda op, arg: STACK.search(arg) and not op.startswith("lea")),
        "vector_stack": yes(lambda op, arg: STACK.search(arg) and VECTOR.search(arg)),
        "vector_rbp": yes(lambda op, arg: FRAME.search(arg) and VECTOR.search(arg)),
        "high": yes(lambda op, arg: HIGH.search(arg)),
        "zmm": yes(lambda op, arg: "%zmm" in arg),
        "ymm": yes(lambda op, arg: "%ymm" in arg),
        "fused": yes(lambda op, arg: re.match(r"vfn?m(add|sub)", op)),
    }


def plus(rows):
    return {col: sum(row[col] for row in rows) for col in rows[0]}


def evaluate(text):
    methods = {}
    for section in text.split("Disassembly of section "):
        name = re.search(r"<\?\?\$render@(.+?)@Key@", section)
        if not name:
            continue
        key = ".".join({"A@": "0", "0": "1", "1": "2", "2": "3"}[s] for s in name[1].split("$0")[1:])
        require(key not in methods and "<unknown>" not in section, ("unknown or duplicate", key))
        body = [(op, args.split(" <")[0].split("#")[0].strip()) for _, op, args in MNEMONIC.findall(section)]
        require(body and any(op == "vmulps" and "%ymm" in a for op, a in body), ("no vector loop", key))
        methods[key] = counts(body)
    require(len(methods) == 18 and set(UNIFORM) <= methods.keys(), ("render coverage", methods.keys()))
    return {
        "all": plus(list(methods.values())),
        "uniform": plus([methods[k] for k in UNIFORM]),
        "by_path": methods,
    }


def judge(a, b):
    base, candidate = a["uniform"], b["uniform"]
    require(not a["all"]["high"] and not a["all"]["zmm"], "unexpected instructions in AVX2")
    potential = candidate["high"] > 0 and candidate["vector_stack"] < base["vector_stack"]
    return {
        "register_hypothesis": potential,
        "hold_width_or_fusion": bool(a["all"]["fused"] or b["all"]["fused"] or b["all"]["zmm"]),
        "stack_change": {k: b["by_path"][k]["vector_stack"] - a["by_path"][k]["vector_stack"] for k in UNIFORM},
    }
