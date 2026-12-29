"""各条件615対の全件照合。CSVの表示精度で比較する。"""

import csv
import json
import sys
from hashlib import sha256
from pathlib import Path

if not __debug__:
    raise RuntimeError("Replay needs the numerical assertions enabled")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
WIDTH = (60, 100, 140)
GRID = {(d, k, v) for d in WIDTH for k in (84, 86, 87, 88, 90) for v in range(1, 43)}


def rows(path, mode):
    with path.open(encoding="utf-8-sig") as fp:
        selected = [r for r in csv.DictReader(fp) if int(r["mode"]) == mode]
    assert all(r.get("cc", "127") == "127" and r.get("bri", "100") == "100" for r in selected)
    result = {(int(r["dyn"]), int(r["k"]), int(r["v"])): r for r in selected}
    assert len(selected) == len(GRID) and result.keys() == GRID
    return result


def step(table):
    return {
        (d, k, v): float(r["body"]) - float(table[d, k, v - 1]["body"])
        for (d, k, v), r in table.items()
        if v > 1
    }


def error(a, b, cols):
    return max(abs(float(a[x][c]) - float(b[x][c])) for x in GRID for c in cols)


def analyse(work):
    source = ROOT / "research/measurements/rd07/command-law.json"
    old = json.loads(source.read_text(encoding="utf8"))["pressure"]
    reference = {(r["width"], r["key"], r["v"]): r for r in old}
    assert len(reference) == len(old) == 47
    tables = {
        (name, m): rows(work / path, m)
        for name, path, modes in [
            ("当時", "old.csv", [8, 7]),
            ("旧調整", "prior/keys.csv", [8, 7, 6, 1]),
            ("現調整", "keys.csv", [8, 7, 6, 1]),
        ]
        for m in modes
    }
    legacy = tables["当時", 8]
    current = tables["現調整", 1]
    retained = ROOT / "artifacts/rd07/dynamic40b/velocity/first/keys.csv"
    if retained.exists():
        assert current == rows(retained, 1)
    digest = sha256(json.dumps(sorted(current.items()), sort_keys=True).encode()).hexdigest()
    result = {"案1の表示値のSHA256": digest}
    delta = {name: step(t) for name, t in tables.items()}
    negative = {name: {x for x, v in d.items() if v < 0} for name, d in delta.items()}
    assert all(len(d) == 615 and min(map(abs, d.values())) > 1e-8 for d in delta.values())
    assert negative["当時", 8] == reference.keys()
    assert negative["現調整", 1] == reference.keys() - {(60, 88, 14)}
    for m in [7, 8]:
        result[f"旧調整{m}と当時の打撃・本体最大差dB"] = error(
            tables["旧調整", m], tables["当時", m], ["attack", "body"]
        )
        assert negative["旧調整", m] == negative["当時", m]
    for name in ["現調整", "旧調整"]:
        for m, n in [(8, 6), (7, 1)]:
            assert negative[name, m] == negative[name, n]
            result[f"{name}{m}と{n}の本体最大差dB"] = error(tables[name, m], tables[name, n], ["body"])
        for m in [8, 7, 6, 1]:
            assert error(tables[name, m], current, ["K", "tint"]) == 0
            assert error(tables[name, m], tables["現調整", m], ["speed"]) == 0
    for c in ["attack", "body", "speed"]:
        t = tables["現調整", 8] if c == "speed" else legacy
        peak = max(
            abs(float(t[d, k, v - 1 + i][c]) - r[c][i]) for (d, k, v), r in reference.items() for i in (0, 1)
        )
        result[f"R28保存47対の{c}最大絶対差"] = peak
        assert peak < 5.01e-7
    changed = sorted(set.union(*negative.values()) - set.intersection(*negative.values()))
    result["符号が変わる対（幅、鍵、上側指令）"] = changed
    result["各条件"] = {
        name + str(m): {
            "幅60・100・140の逆転数": [sum(x[0] == d for x in inv) for d in WIDTH],
            "該当対の本体段差dB": [round(delta[name, m][x], 10) for x in changed],
        }
        for (name, m), inv in negative.items()
    }
    output = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if (HERE / "evidence.json").read_text(encoding="utf8") != output:
        raise ValueError("Does not match retained evidence")
    proof = work / "evidence.json"
    if proof.exists():
        if proof.read_text(encoding="utf8") != output:
            raise ValueError("Local evidence changed")
    else:
        with proof.open("x", encoding="utf8") as log:
            log.write(output)
    print(output)


if __name__ == "__main__":
    if not sys.argv[1].isalnum():
        raise ValueError(sys.argv[1])
    analyse(ROOT / "artifacts/rd07/repeat28" / sys.argv[1])
