"""Same booth, smaller packets. Reassemble the unmodified WAV before first listening."""

import argparse
import base64
import json
import re
from pathlib import Path

from research.experiments.listening import booth as b

CUT = 780000


def transfer(root, session, n, part):
    b.require(re.fullmatch("[a-z][a-z0-9]{1,12}", session) and n > 0, "Question ID")
    folder = root / "public" / session
    packets = folder / "delivery"
    packets.mkdir(exist_ok=True)
    first, second = [packets / f"{n:03d}-{k}.json" for k in ("head", "tail")]
    b.require(not second.exists(), "Already delivered")
    if part == "start":
        data = b.present(root, session, n)
    else:
        b.require(
            part == "tail" or (part == "resume" and (root.name, session, n) == ("d49", "j23", 7)),
            "Invalid continuation",
        )
        files = folder / "receipts"
        b.require(not (files / f"{n:03d}-a.json").exists(), "Already answered")
        q = b.load(files / f"{n:03d}-q.json")
        wav = (folder / f"{n:03d}.wav").read_bytes()
        b.require(q["sha256"] == b.digest(wav) and q["index"] == n and q["session"] == session, "Wrong packet")
        data = {"n": n, "question": q["question"], "wav": base64.b64encode(wav).decode("ascii")}
    raw = data["wav"]
    if part == "tail":
        b.require(b.load(first)["more"] and len(raw) > CUT, "Unexpected continuation")
        b.write(second, {"time": b.now(), "length": len(raw) - CUT})
        return {"suffix": raw[CUT:]}
    b.write(first, {"time": b.now(), "more": len(raw) > CUT, "part": part, "length": len(raw)})
    return data | {"wav": raw[:CUT], "more": len(raw) > CUT, "length": len(raw)}


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("root", type=Path)
    args.add_argument("session")
    args.add_argument("n", type=int)
    args.add_argument("part", choices=("start", "resume", "tail"))
    opt = args.parse_args()
    print(json.dumps(transfer(opt.root, opt.session, opt.n, opt.part)))
