"""Serve each blind excerpt as a separate mono track, in first-presentation order."""

import argparse
import base64
import io
import json
import re
import wave
from pathlib import Path

from research.experiments.listening import booth
from research.experiments.listening.booth import digest, load, require, write

RATE = 24000


def encoded(pcm):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setparams((1, 2, RATE, 0, "NONE", ""))
        w.writeframes(pcm)
    return buf.getvalue()


def pack(out, session, rows):
    folder = out / "public" / session
    (folder / "receipts").mkdir(parents=True)
    (folder / "sent").mkdir()
    screens, manifest, items = [], [], []
    for n, (item, question, parts) in enumerate(rows, 1):
        if item["kind"] == "screen":
            require(n == len(screens) + 1, "Late screen")
            screens.append(item["key"])
        audio = [x.tobytes() for x in parts]
        require(
            0 < len(audio) == len(item["order"]) and all(0 < len(x) <= 580000 for x in audio), "Bad duration"
        )
        wave_data = encoded(b"".join(audio))
        tag = digest(wave_data)
        with (folder / f"{n:03d}.wav").open("xb") as f:
            f.write(wave_data)
        marks = [digest(encoded(x)) for x in audio]
        header = {
            "choices": item["choices"],
            "order": item["order"],
            "sha256": tag,
            "tracks": marks,
            "lengths": [len(x) for x in audio],
        }
        manifest.append(item | header)
        items.append(header | {"question": question})
    write(folder / "questions.json", {"screen": len(screens), "items": items})
    return manifest, screens


def segment(root, session, n, k):
    require(re.fullmatch("[a-z][a-z0-9]{1,12}", session) and n >= 1 and k >= 0, "Index")
    folder = root / "public" / session
    item = load(folder / "questions.json")["items"][n - 1]
    receipts = folder / "receipts"

    def mark(i):
        return folder / "sent" / f"{n:03d}-{i}.json"

    require(not (receipts / f"{n:03d}-a.json").exists() and not mark(k).exists(), "Already answered or sent")
    count = len(item["order"])
    require(k < count, "Packet index")
    if k == 0:
        booth.present(root, session, n)
    else:
        require(load(mark(k - 1))["track"] == item["tracks"][k - 1], "Delivery order")
    require(load(receipts / f"{n:03d}-q.json")["sha256"] == item["sha256"], "Question changed")
    data = (folder / f"{n:03d}.wav").read_bytes()
    require(digest(data) == item["sha256"], "Master changed")
    with wave.open(io.BytesIO(data)) as wav:
        wav.setpos(sum(item["lengths"][:k]) // 2)
        one = encoded(wav.readframes(item["lengths"][k] // 2))
    require(digest(one) == item["tracks"][k], "Segment changed")
    write(mark(k), {"time": booth.now(), "track": digest(one)})
    return {
        "n": n,
        "label": item["order"][k],
        "count": count,
        "question": item["question"],
        "wav": base64.b64encode(one).decode("ascii"),
    }


if __name__ == "__main__":
    a = argparse.ArgumentParser()
    a.add_argument("root", type=Path)
    a.add_argument("session")
    a.add_argument("n", type=int)
    a.add_argument("k", type=int)
    s = a.parse_args()
    print(json.dumps(segment(s.root, s.session, s.n, s.k)))
