"""Build an offline listening companion from the verified 2 × 2 full renders.

リポジトリのルートで Python 3.10 以上、NumPy、SciPy を使用する。
concert.md の concert.piano、全曲 A.wav ～ D.wav と旧版の Atelier フォルダーを用意し、
新しい出力先を指定する。例として次のコマンドを実行する。

python -B -m research.experiments.recital07.listen.build artifacts/recital-proof dist/0.7.0-beta.1/Atelier artifacts/Listening

出力先の index.html をブラウザーで開く。音声以外の配布物は README.txt と
catalog.json。元の録音、譜面と連続比較音声のハッシュは concert.json と照合する。
"""

import argparse
import json
import math
import tempfile
import wave
from pathlib import Path

import numpy as np
from scipy.signal import sosfilt

from research.tools import moonlight_review as review

HERE = Path(__file__).resolve().parent
SCENES = {
    1: ("駆け上がる右手", "高い音へ駆け上がったあと、二つ目の和音にどれくらい重みが残りますか。"),
    9: ("低音の足どり", "短い音の間を縫うように進む低音を、どこまで追えますか。"),
    21: ("高音の歌", "高い音が伸びたあと、次の短い音までひと息でつながって聞こえますか。"),
    49: ("和音の中の旋律", "同じリズムで和音を刻む間に、動いている音を口ずさめますか。"),
    76: ("左手の歌", "右手の細かな音の下で、左手の長い音はどう歌い始めますか。"),
    95: ("静けさへ", "音が遠ざかるにつれて、低く震える音と上の声のどちらが耳に残りますか。"),
    164: ("両手の受け渡し", "下から上まで駆け上がるとき、低い音の響きはどこまで残りますか。"),
    182: ("頂点へ", "音が重なって強くなるところで、いちばん力が集まるのはどの瞬間ですか。"),
    188: ("トリルと下降", "細かく行き来する二音から、流れるような下降へどう移りますか。"),
    189: ("二つの低音", "二度目の低音はどんな強さで入り、どれくらいの間を残しますか。"),
    197: ("最後の和音", "最後の二つの和音を支える低音は、どちらが深く響きますか。"),
}


def checked(path, expected):
    if review.digest(path) != expected:
        raise ValueError(f"Does not match concert.json: {path}")
    return path


def build(masters, beta, out):
    audit = json.loads((HERE.parents[2] / "measurements/recital07/concert.json").read_bytes())
    conditions = audit["conditions"]
    old = review.Take(checked(beta / "examples/moonlight-iii.piano", conditions["A"]["score_sha256"]))
    new = review.Take(checked(masters / "concert.piano", conditions["D"]["score_sha256"]))
    takes = {label: (old if label in "AB" else new,
                     checked(masters / f"{label}.wav", conditions[label]["wav"]["sha256"]))
             for label in "ABCD"}
    if out.exists():
        raise FileExistsError(out)

    # Use the original assembler for the fades and PCM rounding. Only remove the gaps.
    scenes = []
    with tempfile.TemporaryDirectory() as folder:
        reel = Path(folder) / "factorial.wav"
        cues = review.assemble(reel, takes.values())
        checked(reel, audit["factorial"]["sha256"])
        out.mkdir(parents=True)
        (out / "audio").mkdir()
        with wave.open(str(reel), "rb") as stream:
            for i, (m, n) in enumerate(review.CLIPS, 1):
                title, question = SCENES[m]
                bars = str(m) if m + 1 == n else f"{m}–{n-1}"
                tracks = {}
                for (label, (take, path)), cue in zip(takes.items(), cues[f"{m}-{n-1}"], strict=True):
                    start = max(0, take.bar(m) - .08)
                    end = take.bar(n) + (1 if n == 202 else -.035)
                    x = review.read(path, start, end)
                    rms = math.sqrt(np.mean(sosfilt(review.K, x, axis=0) ** 2))
                    url = f"audio/{i:02d}-{label}.wav"
                    stream.setpos(round(cue * review.RATE))
                    pcm = stream.readframes(len(x))
                    if not rms > 0 or len(pcm) != 6 * len(x):
                        raise ValueError(url)
                    with wave.open(str(out / url), "wb") as f:
                        f.setparams((2, 3, review.RATE, 0, "NONE", ""))
                        f.writeframes(pcm)
                    # One peak per column in the seek bar, relative to the excerpt.
                    peaks = np.maximum.reduceat(abs(x).max(axis=1), np.arange(180) * len(x) // 180)
                    tracks[label] = dict(url=url, start_frame=round(start * review.RATE), frames=len(x),
                                         sha256=review.digest(out / url), k_rms=rms,
                                         peaks=np.rint(100 * peaks / peaks.max()).astype(int).tolist())
                quietest = min(track["k_rms"] for track in tracks.values())
                for track in tracks.values():
                    track["gain"] = quietest / track["k_rms"]
                scenes.append(dict(title=title, bars=bars, question=question, tracks=tracks))

    catalog = {"masters": {k: conditions[k]["wav"]["sha256"] for k in takes}, "scenes": scenes}
    (out / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, allow_nan=False) + "\n",
                                      encoding="utf8", newline="\n")
    html = (HERE / "listen.html").read_text(encoding="utf8")
    payload = json.dumps(scenes, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    (out / "index.html").write_text(html.replace("__SCENES__", payload.replace("<", "\\u003c")),
                                    encoding="utf8", newline="\n")
    notes = (HERE / "README.txt").read_text(encoding="utf8")
    (out / "README.txt").write_text(notes, encoding="utf-8-sig", newline="\r\n")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for arg in ("masters", "beta", "out"):
        ap.add_argument(arg, type=Path)
    build(**vars(ap.parse_args()))
