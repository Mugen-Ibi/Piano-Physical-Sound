"""Freeze first responses before evaluating keys. No microphone or device access."""

from pathlib import Path

from research.framework import provenance as p

from .booth import load, require

TAKE = Path(__file__).with_name("TAKE.md")


def receipts(root, code, manifest, complete):
    folder = root / "public" / code
    store = folder / "receipts"
    inventory = load(folder / "questions.json")
    screen = inventory["screen"]
    questions = inventory["items"]
    require(len(questions) == len(manifest) > screen > 0, "Trial count")
    require(
        load(root / "qualify.json")[code] == [q["key"] for q in manifest[:screen]], "Incorrect screening keys"
    )
    last = ""
    answers = []
    log = {}
    for i, (q, item) in enumerate(zip(questions, manifest, strict=True), 1):
        wav = folder / f"{i:03d}.wav"
        digest = p.digest(wav)
        require(q["sha256"] == digest == item["sha256"], "Wrong signal")
        issue, reply = [store / f"{i:03d}-{k}.json" for k in "qa"]
        if not issue.exists() and not complete:
            break
        note = load(issue)
        when = note.pop("time")
        require(
            last <= when and note == {"session": code, "index": i, "sha256": digest, "question": q["question"]},
            "Presentation",
        )
        log[issue.name] = p.digest(issue)
        if not reply.exists() and not complete:
            break
        response = load(reply)
        log[reply.name] = p.digest(reply)
        require(all(response[k] == v for k, v in note.items()), "Unrelated answer")
        c = response["answer"]
        require(
            when <= response["time"]
            and (c in tuple(q["choices"]) or c == "INVALID")
            and response["reason"].strip()
            and (c == "INVALID" or 1 <= response["confidence"] <= 4),
            "Incorrect response",
        )
        require(i == len(answers) + 1, "Non-sequential presentation")
        last = response["time"]
        answers.append(response)
    require(set(log) == {f.name for f in store.iterdir()}, "Missing, changed or duplicate answer")
    require(
        not complete or (len(answers) == len(questions) and not any(x["answer"] == "INVALID" for x in answers)),
        "Not a complete session",
    )
    return {"complete": complete, "questions": p.digest(folder / "questions.json"), "log": log}, answers


def collect(root, attested, expected):
    meta = load(root / "sealed.json")
    require(
        p.digest(root / "sealed.json") == expected and p.digest(root / "qualify.json") == meta["checks"],
        "Changed key",
    )
    require(
        all(p.digest(p.ROOT / name) == value for name, value in meta["scripts"].items()), "Changed preparation"
    )
    require(set(attested) == set(meta["sessions"]), "Which listeners heard the supplied audio?")
    files = {
        "record": expected,
        "direct": attested,
        "instructions": p.digest(TAKE),
        "review": p.digest(__file__),
        "sessions": {},
    }
    answers = {}
    for code, series in meta["sessions"].items():
        files["sessions"][code], answers[code] = receipts(
            root,
            code,
            series,
            attested[code],
        )
    return files, answers, meta


def freeze(root, attested, expected):
    files, _, _ = collect(root, attested, expected)
    p.write_new(root / "frozen.json", {"time": p.timestamp(), "files": files})
    print("Response seal", p.digest(root / "frozen.json"))


def score(root):
    path = root / "frozen.json"
    frozen = load(path)["files"]
    files, answers, meta = collect(root, frozen["direct"], frozen["record"])
    require(frozen == files, "Changed receipts")
    outcome = {}
    for code, rows in answers.items():
        obs = []
        for item, r in zip(meta["sessions"][code], rows):
            hit = r["answer"] == item["key"] if item.get("key") else None
            obs.append(item | r | {"correct": hit})
        controls = {}
        for k in ("screen", "control"):
            picks = [o["correct"] for o in obs if o["kind"] == k]
            controls[k] = [sum(picks), len(picks)]
        valid = files["direct"][code] and all(k == n for k, n in controls.values())
        outcome[code] = {"valid": valid, "controls": controls, "observations": obs}
    return outcome, {
        "freeze": p.digest(path),
        "source": frozen["record"],
        "instructions": p.digest(TAKE),
        "scorer": p.digest(__file__),
    }
