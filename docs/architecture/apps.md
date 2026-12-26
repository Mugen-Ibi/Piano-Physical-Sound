# A05　楽譜・編集・再生開始位置の境界

[構造移行](migration.md)のアプリ側。分岐点は A06 の 8962d46。照合用 CLI を先に作成し、同じコミットから展開した別ビルドでアプリ層の変更を確認する。独立した比較では音源・WAV レンダラー・CLI の実装を固定し、統合後の測定とは区別する。[試験記録](../../measurements/architecture/apps.json)。

## 依存と所有権

~~~mermaid
flowchart LR
  desktop["Piano / Window"] --> session["atelier_session"]
  desktop --> view["atelier_view / Direct2D, DirectWrite"]
  view --> session
  view --> core["Atelier::Core"]
  desktop --> host["host / WASAPI, WinMM"]
  cli["atelier"] --> host
  desktop --> renderer["repertoire / WAV"]
  cli --> renderer
  host --> session
  host --> core
  host --> score["atelier_score"]
  session --> score
  renderer --> score
  renderer --> core
~~~

- **楽譜**　既存の score/score.h を維持。files.cpp が拡張子、通常ファイルとサイズを確認し、読み切れなければ拒否する。Windows での出力は従来どおり CREATE_NEW で作成し、ディスク種別・書込量・フラッシュを確認する。テキストと SMF はそれぞれ text.cpp、midi.cpp でバイト列を扱う。両形式とも score.cpp が演奏順、発音と記譜の対応、長さ、密度を検査し、必要なペダル解除を末尾に補う。
- **時間**　TempoMap は四分音符単位の拍と秒の対応を所有する。既定は毎分120拍。同時刻は入力順で最後のテンポが優先される。テキストのペダル点も変換前は拍で保持する。ゲートは拍の長さに、個別の遅れは変換後にミリ秒単位で適用する。analysis.cpp は発音順で演奏を調べ、記譜上の拍で小節・区間を割り当てる。集計中に借りた声部名の参照は JSON 返却時点で破棄する。
- **編集**　ScoreEditor が演奏用の Score、発音番号からイベントへの対応、履歴と保存済みの強さを所有する。再生・書出し用の読み取り専用スナップショットを共有した後の初回編集で複製する。ウィンドウが担当するのは座標、選択、処理の起動・完了と通知。非同期処理が成功して返した版との比較で未保存を判定する。書出し中の楽曲切替を禁止し、WAV と .piano からの MIDI 書出しでは保存基準を更新しない。
- **演奏**　session/performance.cpp が鍵盤の打鍵位置とアクセント、開始時点より前のイベントからの保持状態を扱う。開始位置と同時刻のイベントは音声側で処理する。ソステヌートは踏み込み時に保持された鍵、ソフトは打鍵時の深さを使う。既に離した音の余韻は復元しない。Host の制御スレッドが再生世代と共有所有権を管理し、音声側には固定長のコマンドと借用ポインターを渡す。従来の play(const Score&) は停止するまで呼び出し側が寿命と不変性を保証する。

## 試験

Windows x64 Release でルートから実行。試験用ビルドでは GUI、WASAPI、WinMM に依存しない楽譜と編集処理だけを指定できる。

~~~powershell
cmake -S . -B artifacts/apps-check -A x64
cmake --build artifacts/apps-check --config Release -j 2
ctest --test-dir artifacts/apps-check -C Release --output-on-failure
~~~

~~~sh
cmake -S . -B artifacts/apps-offline -G Ninja -DCMAKE_BUILD_TYPE=Release -DATELIER_BUILD_APPS=OFF -DATELIER_BUILD_BENCHMARKS=OFF
cmake --build artifacts/apps-offline --target score_test notation_test session_test -j 2
ctest --test-dir artifacts/apps-offline -R '^(score|notation|session)$' --output-on-failure
~~~

- score は従来の楽譜ファイル入出力・編集・拒否試験。notation はメモリ上でテンポの前後と逆変換、区間、SMF 往復、和音編集、壊れた入力を確認する。session は保存中の再編集・履歴分岐・入力・シーク境界を確認する。
- デバイスを開く host_test および GUI はビルドのみ。実機再生、画面描画、実入力の遅延やコールバックの期限は未検証。Windows 固有の接続・キュー制御は host.cpp に残る。

## 照合結果と再現

A06 だけに本変更を適用した Windows 版で既存17件と追加2件の CTest が全て通った。Ubuntu 26.04.1 の WSL、GCC 15.2.0、Ninja でも上の3件が通った。Linux での試験は対象を絞っており、デスクトップを移植したという意味ではない。

Windows で A06 と候補の CLI に Git アーカイブ由来の同じ9曲を与えた。各曲で MIDI と先頭音を強さ97に変更した楽譜を保存し、この2ファイルと原譜の各々に check、notes、events を実行。2出力ファイルと9標準出力、全曲で計99件の SHA-256 が一致した。標準出力の時刻は CLI の出力精度で比較している。さらに [A0 の署名](../../measurements/architecture/before-signal.json) と候補の全9曲の入力、WAV、MIDI、フレーム数、WAV バイト数が一致した。計38,141,103フレーム、48 kHz、ステレオ24 bit。出力ファイルと実行バイナリの識別用ハッシュは別扱いとし、実行バイナリ同士の一致は要求しない。

CLI 比較の再現には、[復旧手順](migration.md)のコミットを 8962d46 に替えて作った A06 の CLI と候補の CLI を使う。次の例は Windows で候補のリポジトリ直下から実行する。改行も照合するので examples は A06 のアーカイブから読み込む。下記の old、new、scores は実際のビルド先と展開先に合わせる。出力先は CLI が書き込めるリポジトリ配下の新規フォルダーとする。

~~~python
from pathlib import Path
from subprocess import check_output
import hashlib
import json
import sys

old = Path("artifacts/recovery/A06/bin/Release/atelier.exe").resolve()
new = Path("artifacts/apps-check/Release/atelier.exe").resolve()
scores = Path("artifacts/recovery/A06/source/examples").resolve()
work = Path("artifacts/apps-compare").resolve()
work.mkdir(parents=True)
expected = json.loads(Path("measurements/architecture/apps.json").read_bytes())
for name, hashes in expected["a06_cli"]["matched_sha256"].items():
    for tag, exe in (("a06", old), ("candidate", new)):
        source = scores / name
        edit = work / (tag + "-" + name)
        midi = edit.with_suffix(".mid")
        check_output([exe, "midi", source, midi])
        check_output([exe, "velocity", source, edit, "1=97"])
        actual = {}
        for label, path in (("source", source), ("midi", midi), ("edit", edit)):
            actual[label] = hashlib.sha256(path.read_bytes()).hexdigest()
            for cmd in ("check", "notes", "events"):
                raw = check_output([exe, cmd, path])
                actual[label + "_" + cmd] = hashlib.sha256(raw).hexdigest()
        if actual != hashes:
            raise ValueError((name, tag))

sys.path.insert(0, "benchmarks")
from snapshot import render_examples

reference = json.loads(Path(expected["a0_examples"]["reference"]).read_bytes())
if render_examples(new, work, scores) != reference["examples"]:
    raise ValueError("WAV or MIDI comparison failed")
~~~

## 追加段階　Windows の描画と入力

上記のアプリ変更を適用した版を固定し、さらに画面を分離した。Window が操作状態と編集対象を所有し、描画ごとに再生位置、稼働・再生・保存状態を取得する。描画中のすべての音符は同一の再生状態を使う。再生開始・終了が描画に重なれば次のフレームで反映される。音声スレッド、キュー、エンジン、CLI はこの追加段階では変更しない。

- desktop/view.cpp は Direct2D と DirectWrite の資源を保持し、1回の描画中だけ UI 状態、統計、編集対象を借用する。Host のメソッド呼出しや保存処理の起動は行わない。
- desktop/layout.cpp が表示倍率、鍵盤の矩形、操作対象、編集列のスクロールを管理する。ウィンドウは描いた領域をそのままクリック・ドラッグ判定に使う。
- Windows x64 Release で layout を含む CTest 20/20。layout は画面を開かず、4サイズの88鍵の中心、黒鍵の優先順位、表示範囲、列境界、和音選択、リサイズ後の古い操作対象の破棄などを調べる。

別途、隔離先の新旧コードで Canvas を記録器に差し替え、固定値の再生状態・統計とテスト用の譜面を与えた。4サイズ、10状態、3通りのマウス位置を組み合わせた120画面で、描画命令、鍵と操作対象の矩形を含む106,381件、3,454,607バイトが一致した。これはローカルの補助照合。記録器は配布対象外で、画素、フォントの実際の表示、実入力や非同期の状態遷移は検証していない。追加段階の記録は apps.json の ui_followup に分けた。
