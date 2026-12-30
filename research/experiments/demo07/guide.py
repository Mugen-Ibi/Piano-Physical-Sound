"""Package the DEMO07 accompaniment separately from the installed instrument."""

import argparse
import json
import subprocess
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from distribution.build_kit import SONGS_07, archive, digest, inventory, require, sums, write

PRODUCT = "bfca398034f326cbc231181e447322a07e958836"
ABOUT = (
    """Atelier 0.7.0-beta.1　演奏の聴き比べ

このフォルダー全体を展開し、index.html を Edge などのブラウザーで開きます。
通信やインストールは不要です。小さい音量からお試しください。
最初は《月光》第3楽章の冒頭です。B の選択欄で、4つの解釈を順に聴けます。
「音源を比べる」に切り替えると、同じ演奏で音源の変更だけを確認できます。
各音声の再生バーで単独再生できます。区間や版を変えると再生は止まります。

・old は v0.6.0 の音源による従来演奏。石段のこだまは当時未収録です。
・base は 0.7.0-beta.1 の音源による従来演奏。石段のこだま以外で配布に採用しました。
・take は小品の試作。石段のこだまだけ配布に採用しました。
・pulse、arc、clarity、motion は《月光》第3楽章の試作で、いずれも未採用です。
・同じ曲の区間を比較します。テンポや間の違いも含めてお聴きください。

音声は全曲を通して合成したステレオ録音の切り出しです。小節の80 ms手前（曲頭は0）
から次区間の35 ms手前まで、最終区間は書き出し時の4秒の余白のうち約1秒まで。
冒頭以外の入り15 msと出口40 msだけをフェード処理しています。WAV自体は元の音量です。
「全曲の平均レベルを揃える」は、曲ごとに各版の全時間・左右のK重み付き平均電力を計算し、
最も小さな版に合わせて一定量だけ下げます。全区間で同じ値です。ゲート処理はありません。
再生バーの音量を手動で変えると一致しません。チェックを入れ直すと戻ります。
機器がブラウザーからの音量調整に対応しない場合は、原音量でお聴きください。
独立評価には24 kHzモノの匿名提示を使いました。このガイドは版名と判断を表示する試聴用です。
評価はGPT 6.3 Astraの別セッションで実施しました。人による評価や実演との同等性を表しません。

catalog.jsonに全曲版のハッシュ、音量補正値、区間ごとの秒数とハッシュを収録しています。
SHA256SUMS.txtは検証用です。全曲の配布演奏は別のWindows版のRecordingsに入っています。
製品ソース　"""
    + PRODUCT
    + """

以下は製品版の出典と利用条件です。この試聴集には旧版と試作の抜粋も含みます。
本体・演奏データ・比較素材の新たな再配布許諾を与えるものではありません。

"""
)


def git(*args):
    return subprocess.check_output(["git", *args]).decode("utf8").replace("\r\n", "\n")


def companion(folder, output):
    data = json.loads((folder / "catalog.json").read_bytes())
    require(tuple(data) == SONGS_07, "Song sequence")
    expected = {}
    count = 0
    for song, info in data.items():
        require(info["selected"] == ("take" if song == "echo" else "base"), "Selection")
        for i, scene in enumerate(info["scenes"], 1):
            count += 1
            require(scene["tracks"].keys() == info["versions"].keys(), "Takes")
            for label, t in scene["tracks"].items():
                filename = f"audio/{song}-{i:02d}-{label}.wav"
                require(filename == t["url"], "Audio URL")
                expected[filename] = t["sha256"]
    require(count == 54 and len(expected) == len(set(expected.values())) == 208, "Coverage or repeats")
    html = Path(__file__).with_name("listen.html").read_text(encoding="utf8")
    require(html.count("__SCORES__") == 1, "Missing placeholder")
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    for filename, contents in {
        "index.html": html.replace("__SCORES__", payload),
        "README.txt": ABOUT + git("show", PRODUCT + ":distribution/windows/NOTICES.md"),
    }.items():
        path = folder / filename
        if not path.exists():
            write(path, contents)
        require(path.read_bytes() == contents.encode("utf8"), "Stale page or notes")
    if not output:
        return
    files = inventory(folder)
    for filename, value in expected.items():
        require(files.get(filename) == value, f"Audio mismatch {filename}")
    require(set(files) == set(expected) | {"catalog.json", "README.txt", "index.html"}, "Unexpected file")
    require(
        folder.name == "Listening" and not output.exists() and not Path(str(output) + ".sha256").exists(),
        "Target",
    )
    write(folder / "SHA256SUMS.txt", sums(files))
    stamp = datetime.fromtimestamp(int(git("show", "-s", "--format=%ct", PRODUCT)), UTC).timetuple()[:6]
    archive(folder, output, stamp)
    with zipfile.ZipFile(output) as z:
        require(z.testzip() is None and len(z.infolist()) == len(files) + 1, "Corrupt ZIP")
    print(output, output.stat().st_size, digest(output))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("--seal", type=Path, help="New ZIP path after preview")
    args = ap.parse_args()
    companion(args.folder, args.seal)
