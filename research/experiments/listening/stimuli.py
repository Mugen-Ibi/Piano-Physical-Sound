"""Two-part audio and qualification trials. Main labels stay outside the public set."""

import io
import wave

import numpy as np

from .booth import digest, require, write

RATE = 48000
SECONDS = 1.60
N = round(RATE * SECONDS)
PAUSE = RATE // 2
CHOOSE = "AかBを選んでください。"
MATCH = "A、Bのうち該当する方を選択。同じに聴こえた場合はSを選択。"


def encode(parts, pause=PAUSE):
    data = []
    for part in parts:
        require(part.shape == (N, 2) and np.isfinite(part).all(), "Invalid stereo")
        if data:
            data.append(np.zeros((pause, 2)))
        data.append(part)
    mix = np.vstack(data)
    peak = np.max(abs(mix))
    require(peak > 0, "Empty stimulus")
    pcm = np.rint(mix * (30000 / peak)).astype("<i2")
    stream = io.BytesIO()
    with wave.open(stream, "wb") as f:
        f.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        f.writeframes(pcm.tobytes())
    return stream.getvalue()


def screens(rng):
    t = np.arange(N) / RATE
    tone = np.sin(2 * np.pi * rng.uniform(350, 700) * t)

    def stereo(s):
        return np.repeat((s / np.sqrt(np.mean(s * s)))[:, None], 2, axis=1)

    def beeps(n):
        return tone * np.sin(np.pi * np.minimum(1, (t * n / SECONDS % 1) * 2)) ** 2

    def sweep(sign):
        return np.sin(2 * np.pi * (700 + sign * 340 * (t / SECONDS - 1)) * t)

    noise = np.random.default_rng(rng.getrandbits(64)).normal(size=N)
    a, b = beeps(4), beeps(2)
    cases = [
        ("count", "短い音の回数が多いのはどちらですか。", a, b, CHOOSE),
        ("sweep", "音程が上がるのはどちらですか。", sweep(1), sweep(-1), CHOOSE),
        ("noise", "雑音はどちらですか。", noise, tone, CHOOSE),
        ("decay", "音が長く持続するのはどちらですか。", tone * np.exp(-t), tone * np.exp(-14 * t), MATCH),
        ("attack", "音量が徐々に大きくなるのはどちらですか。", tone * t**2, tone * np.exp(-3 * t), MATCH),
        ("copy", "音が長く持続するのはどちらですか。", a, a, MATCH),
    ]
    rng.shuffle(cases)
    for name, prompt, x, y, tail in cases:
        k = "S" if x is y else rng.choice("AB")
        choices = "ABS" if tail == MATCH else "AB"
        yield (
            {"id": name, "kind": "screen", "key": k},
            prompt + tail,
            choices,
            [stereo(z) for z in ((y, x) if k == "B" else (x, y))],
        )


def pack(root, code, cases):
    folder = root / "public" / code
    folder.mkdir(parents=True)
    (folder / "receipts").mkdir()
    screen = []
    trials = []
    public = []
    for i, (record, question, choices, parts) in enumerate(cases, 1):
        wav = encode(parts)
        with (folder / f"{i:03d}.wav").open("xb") as f:
            f.write(wav)
        token = digest(wav)
        if record["kind"] == "screen":
            require(len(screen) == i - 1, "Late qualification trial")
            screen.append(record["key"])
        public.append({"question": question, "choices": choices, "sha256": token})
        trials.append(record | {"sha256": token})
    write(folder / "questions.json", {"screen": len(screen), "items": public})
    return trials, screen
