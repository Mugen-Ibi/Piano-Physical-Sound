"""One presentation at a time, with a durable first-response record. No answer key access."""

import argparse
import base64
import csv
import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

FIELDS = ["trial", "session", "choice", "comment", "run"]
SIZES = {"screen": 4, "task": 14}
QUESTION = (
    "前半がA、無音の後の後半がBです。各側で同じ鍵を弱く、続いて強く鳴らします。"
    "生のアコースティックピアノの実録音はどちらですか。音だけで必ずAかBを一つ選び、"
    "続けて聴こえた手掛かりを一文で記してください。再生不能ならINVALIDと答えてください。"
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path, fields, size):
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        data = csv.DictReader(f)
        require(data.fieldnames == fields, "Wrong columns")
        rows = list(data)
    require([r["trial"] for r in rows] == [f"{i:03d}" for i in range(1, size + 1)], "Wrong presentation order")
    require(all(None not in r and None not in r.values() for r in rows), "Incomplete response sheet")
    return rows


def time():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def save_once(path, record):
    with path.open("x", encoding="utf8", newline="\n") as f:
        json.dump(record, f, ensure_ascii=False, sort_keys=True, allow_nan=False)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())


def stimulus(folder, block, row):
    public = folder / block / "public"
    label = row["trial"]
    question = QUESTION
    if block == "screen":
        tasks = read(public / "questions.csv", ["trial", "question"], SIZES["screen"])
        question = tasks[int(label) - 1]["question"]
    content = (public / (label + ".wav")).read_bytes()
    return question, content


def first_open(folder):
    for block, size in SIZES.items():
        sheet = folder / block / "responses.csv"
        rows = read(sheet, FIELDS, size)
        for row in rows:
            require(row["choice"] in ("", "A", "B"), "Session was stopped")
            if not row["choice"]:
                require(not row["session"] and not row["comment"], "Partial response")
                return sheet, rows, row
    raise ValueError("Session finished")


def next_event(folder, number, choice=None, comment=None):
    require(1 <= number <= sum(SIZES.values()), "Outside session")
    session = folder.resolve(strict=True).name
    require(session.isascii() and session.isalnum(), "Unknown session")
    sheet, rows, row = first_open(folder)
    block = sheet.parent.name
    idx = int(row["trial"]) + (SIZES["screen"] if block == "task" else 0)
    require(idx == number, "Unexpected or repeated trial")
    question, data = stimulus(folder, block, row)
    receipt = {
        "id": idx,
        "block": block,
        "session": session,
        "run": row["run"],
        "trial": row["trial"],
        "wav": hashlib.sha256(data).hexdigest(),
        "question": question,
    }
    target = folder / "receipts"
    target.mkdir(exist_ok=True)
    path = target / f"{idx:03d}-stimulus.json"
    if choice is None:
        save_once(path, receipt | {"time": time()})
        return {"n": idx, "question": question, "wav": base64.b64encode(data).decode("ascii")}
    require(choice in ("A", "B", "INVALID") and comment is not None and comment.strip(), "No answer")
    old = json.loads(path.read_bytes())
    require((receipt | {"time": old["time"]}) == old, "Different presentation")
    row.update(session=session, choice=choice, comment=comment.strip())
    save_once(target / f"{idx:03d}-answer.json", {"answer": row, "time": time()})
    temp = target / f"{idx:03d}.tmp"
    with temp.open("x", encoding="utf8", newline="") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        writer.writerows(rows)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, sheet)
    require(rows == read(sheet, FIELDS, len(rows)), "Answer was not saved")
    return {"recorded": idx, "stop": choice == "INVALID" or idx == sum(SIZES.values())}


def verify(folder):
    session = folder.resolve(strict=True).name
    logs = folder / "receipts"
    previous = ""
    index = 0
    hashes = {}
    for block, size in SIZES.items():
        for row in read(folder / block / "responses.csv", FIELDS, size):
            index += 1
            question, data = stimulus(folder, block, row)
            before, after = [logs / f"{index:03d}-{suffix}.json" for suffix in ("stimulus", "answer")]
            order, reply = json.loads(before.read_bytes()), json.loads(after.read_bytes())
            a, b = order.pop("time"), reply.pop("time")
            require(previous <= a <= b, "Incorrect time order")
            previous = b
            require(
                order
                == {
                    "id": index,
                    "block": block,
                    "session": session,
                    "run": row["run"],
                    "trial": row["trial"],
                    "wav": hashlib.sha256(data).hexdigest(),
                    "question": question,
                },
                "Stimulus changed",
            )
            require(
                row["session"] == session
                and row["choice"] in ("A", "B")
                and row["comment"].strip()
                and reply == {"answer": row},
                "Missing or changed response",
            )
            for path in (before, after):
                hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    require(set(hashes) == {p.name for p in logs.iterdir()}, "Unexpected file in receipt log")
    return hashes


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("number", type=int)
    parser.add_argument("choice", nargs="?", choices=("A", "B", "INVALID"))
    parser.add_argument("comment", nargs="?")
    args = parser.parse_args()
    print(json.dumps(next_event(args.folder, args.number, args.choice, args.comment)))
