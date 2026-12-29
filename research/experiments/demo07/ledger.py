"""DEMO07. Cross-check sealed delivery logs and retain every first answer, including failed controls."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from research.experiments.listening import proof
from research.experiments.listening.booth import load, require
from research.framework import provenance as p


def digest_log(folder, rows, series, complete):
    questions = load(folder / "questions.json")["items"]
    sent = {}
    for i, (q, m) in enumerate(zip(questions, series, strict=True), 1):
        require(all(q[k] == m[k] for k in ("choices", "order", "sha256", "tracks", "lengths")), "Prompt fields")
        require(len(q["tracks"]) == len(q["lengths"]) == len(q["order"]), "Track count")
        if m["kind"] == "control":
            require(len(set(q["tracks"])) == 1 and m["key"] == "S", "Nonidentical negative control")
        if i > len(rows) or rows[i - 1]["answer"] == "INVALID":
            require(not complete, "Missing or invalid answer")
            break
        last = load(folder / "receipts" / f"{i:03d}-q.json")["time"]
        for k, tag in enumerate(q["tracks"]):
            path = folder / "sent" / f"{i:03d}-{k}.json"
            rec = load(path)
            require(
                rec["track"] == tag and last <= rec["time"] <= rows[i - 1]["time"], "Changed delivery sequence"
            )
            last = rec["time"]
            sent[path.name] = p.digest(path)
    if complete:
        require(set(sent) == {f.name for f in (folder / "sent").iterdir()}, "Wrong sent directory")
    return hashlib.sha256(json.dumps(sent, sort_keys=True).encode()).hexdigest()


def check_pair(series):
    a, b = ([m for m in items if m["kind"] == "primary"] for items in series.values())
    for x, y in zip(a, b, strict=True):
        require(all(x[k] == y[k] for k in ("id", "group", "bars", "last", "choices")), "Changed scene")
        require(x["tracks"] == y["tracks"][::-1], "Not a reversal")
        require(
            [x["identity"][i] for i in x["order"]] == [y["identity"][j] for j in y["order"][::-1]],
            "Wrong mapping",
        )


def write_once(f, data):
    if f.exists():
        require(f.read_bytes() == data, "Different existing evidence")
    else:
        with f.open("xb") as out:
            out.write(data)


def compact(content):
    return (json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def record(root, out):
    outcome, ids = proof.score(root)
    meta = load(root / "sealed.json")
    check_pair(meta["sessions"])
    # proof also pins its general TAKE file. HEAR is the actual listener instruction.
    ids["legacy_take"] = ids.pop("instructions")
    ids["instructions"] = p.digest(Path(__file__).with_name("HEAR.md"))
    require(ids["instructions"] == meta["scripts"]["research/experiments/demo07/HEAR.md"], "HEAR changed")
    ids["ledger"] = p.digest(__file__)
    audit = {k: v for k, v in meta.items() if k != "sessions"} | {"ids": ids, "panels": {}}
    log = []
    direct = load(root / "frozen.json")["files"]["direct"]
    for code, result in outcome.items():
        obs = result["observations"]
        seal = digest_log(root / "public" / code, obs, meta["sessions"][code], direct[code])
        result["valid"] = result["valid"] and result["controls"] == {"screen": [6, 6], "control": [2, 2]}
        audit["panels"][code] = {
            "complete_direct": direct[code],
            "valid": result["valid"],
            "sent": seal,
            "controls": result["controls"],
        }
        counts = {}
        print(code, result["valid"], result["controls"])
        for item in obs:
            row = {k: v for k, v in item.items() if k not in ("tracks", "lengths")}
            row["use"] = result["valid"] and item["kind"] == "primary"
            if item["kind"] == "primary":
                row["pick"] = item["identity"].get(item["answer"], item["answer"])
                if item["last"]:
                    print(
                        item["id"], dict(counts.get(item["id"], {})), "overall", row["pick"], row["confidence"]
                    )
                else:
                    counts.setdefault(item["id"], Counter())[row["pick"]] += 1
            log.append(compact(row))
    out.mkdir(parents=True, exist_ok=True)
    path = out / (root.name + ".jsonl")
    write_once(path, b"".join(log))
    audit["replies_sha256"] = p.digest(path)
    lines = [compact({key: value}) for key, value in audit.items()]
    write_once(out / (root.name + "-audit.jsonl"), b"".join(lines))


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("root", type=Path)
    a.add_argument("--out", type=Path, default=Path("research/measurements/demo07"))
    args = a.parse_args()
    record(args.root, args.out)
