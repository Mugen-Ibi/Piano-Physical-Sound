"""Anonymous single-use WAV presentation for development listening sessions."""

import argparse
import base64
import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path


def require(test, message):
    if not test:
        raise ValueError(message)


def load(file):
    return json.loads(file.read_bytes())


def write(file, data):
    with file.open("x", encoding="utf8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, sort_keys=True, allow_nan=False)
        f.write("\n")


def now():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def qualify(root, session, answers):
    # No scoring information about the main task is available to the presenter.
    checks = load(root / "qualify.json")[session]
    require(bool(checks), "No screen")
    for i, c in enumerate(checks, 1):
        if load(answers / f"{i:03d}-a.json")["answer"] != c:
            return False
    return True


def present(root, session, n, reply=None):
    require(bool(re.fullmatch(r"[a-z][a-z0-9]{1,12}", session)), "Bad code")
    folder = root / "public" / session
    questions = load(folder / "questions.json")
    nscreen = questions["screen"]
    total = len(questions["items"])
    require(1 <= n <= total, "Bad index")
    receipts = folder / "receipts"
    stimulus = receipts / f"{n:03d}-q.json"
    answer = receipts / f"{n:03d}-a.json"
    if n > 1:
        previous = load(receipts / f"{n - 1:03d}-a.json")
        require(previous["answer"] != "INVALID", "Stopped")
    if n > nscreen:
        require(qualify(root, session, receipts), "Screen incomplete")
    item = questions["items"][n - 1]
    header = {"session": session, "index": n, "question": item["question"], "sha256": item["sha256"]}
    if reply is None:
        wav = (folder / f"{n:03d}.wav").read_bytes()
        require(digest(wav) == item["sha256"], "Wrong stimulus")
        write(stimulus, header | {"time": now()})
        return {"n": n, "question": header["question"], "wav": base64.b64encode(wav).decode("ascii")}
    sent = load(stimulus)
    t = sent.pop("time")
    require(sent == header, "Changed trial")
    key, confidence, reason = reply
    require(
        key in [*item["choices"], "INVALID"]
        and bool(reason.strip())
        and (key == "INVALID" or confidence in (1, 2, 3, 4)),
        "Answer, confidence and reason required",
    )
    stamp = now()
    require(stamp >= t, "Incorrect ordering")
    write(answer, header | {"time": stamp, "answer": key, "confidence": confidence, "reason": reason})
    stop = n == total or key == "INVALID" or (n == nscreen and not qualify(root, session, receipts))
    return {"saved": n, "continue": not stop}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("session")
    parser.add_argument("index", type=int)
    parser.add_argument("answer", nargs="?")
    parser.add_argument("confidence", nargs="?", type=int)
    parser.add_argument("reason", nargs="?")
    args = parser.parse_args()
    reply = None if args.answer is None else (args.answer, args.confidence, args.reason)
    print(json.dumps(present(args.root, args.session, args.index, reply)))
