# R39 SSE2候補の引継ぎ

2026-12-26 23:16 UTC 準備完了。計時未実施。事前条件は PLAN.md。製品のソース・Git登録は変更していない。基準は R31p の 343395634626770e59993156249754617a36f763。各 tree/engine は git archive から独立生成。差分は lean/r39.diff と shared/r39.diff。変更対象は physics/strings.cpp のみ。lean は汎用経路に加えて損失ゼロの定常と重み1の打鍵だけを高速化。shared はSSE2でもAVX2と同じ経路選択を使い、ソフトペダルなどで重みが付く打鍵にも適用する。どちらもSSE2で出力は従来どおり1サンプルごとに加算する。

## 確認結果

|Windows x64 Release|基準|lean|shared|
|---|---:|---:|---:|
|SSE2 strings.obj コード bytes|97702|138325|197139|
|同命令数|20256|28650|40816|
|AVX2 strings.obj コード bytes|224136|224136|224136|
|A03 exe bytes|724992|750592|791040|
|Key bytes|14656|14656|14656|
|Bank bytes|1313728|1313728|1313728|

* asm.json は llvm-objdump、coff.json は COFF コードセクションごとの長さと再配置前バイトを連結した SHA-256。SSE2側のAVX命令・両幅のFMAなし。AVX2側のコードハッシュ一致。リンク後の配置と実行速度を保証するものではない。lean の増分は約42%、shared は約102%。shared は選択ロジックの重複が少ない一方、テンプレートの実体化が増える。
* proof.json の states は R30 の全鍵・96列出力と12時点の内部状態。44100/48000/50003/96000 Hz × FTZ・DAZ同時オン/オフ × SSE2/AVX2 × 6分割（可変、1/7/8/31/64）計96条件。幅・レート・FTZ/DAZ ごとに全分割と全案がバイト一致。支持、途中解除、範囲外の持ち上げ量、発音終了境界を含む。
* attacks.json は R31 の96 kHz・64/88鍵・32/64/192フレーム・初打/再打/強さとCC67変更の全体出力と両幅の直接バンク（計54件）。予測圧縮量・接触力・鍵・反復数の時系列も照合。別に44.1/48/96 kHz × 2幅 × 6分割で境界36件。各案間の出力・履歴一致。proof.json の sse は全体側を明示的にSSE2へ固定した追加18件と境界18件。既存計測コードの時計関数は無効化。
* ready.json は4条件×2幅の A03 無時計試験で全案のステレオが同幅内でバイト一致。指定バックエンド、非有限値、出力長、再生中の計測対象C++確保・解放ゼロを確認。bench/capacity.cpp はリポジトリの A03 本体と一致。単一の capacity.obj を3つの atelier_core.lib に別々にリンク。bench/untimed.cpp は時計を外した検証専用。計測本体は未起動。test_lab.py で人工数値による順序・集計テスト済み。
* 譜面は bench/*.events の合成イベント4種。既存録音・評価群・最終分割を使用していない。起動前ごとに共通オブジェクトとソース、計測スクリプト、生成譜面と再生成した入力、対象exeをハッシュ照合する。self は基準exeの再起動。正式計測時はPCMを無時計版のハッシュと比較し、全呼出・空計測の生値を raw.bin、メタデータとハッシュを runs.jsonl に残す。

## 専用枠での計測

リポジトリ直下から以下を実行。候補選抜は主2条件から行い、自己比較と保留条件は report.json を併読。各 metrics の base / candidate は試行ごとの算術平均、中央値、p95、p99、p99.9、最大。pct は対変化率の第1四分位・中央値・第3四分位。misses は初回を含む全超過。cold は0.3秒未満のため平均・p99の定常欄なし。early_late は2～18呼出、warm_late は0.3秒後のみ。CPU固定・電源変更なし。実機がSSE2専用CPUではない点、起動ごとのばらつき・小標本の上側分位に注意。

~~~powershell
Set-Location artifacts/rd07/r39
python -B test_lab.py
python -B -c "from formal import *; print(len(ready()['signals']))"
# 以下は専用枠の指定後のみ
python -B formal.py record screen --slot-confirmed
python -B formal.py report screen
# 別枠で選抜案が lean の場合。shared の場合は lean を shared に変える。
python -B formal.py record lean --slot-confirmed
python -B formal.py report lean
~~~

screen は126対、追試は312対。専用枠の予約目安はそれぞれ1～3分、3～7分。各 trial-* ディレクトリは新規作成のみ。

## 再構築

同じリポジトリの artifacts/rd07/ 直下の新しい空フォルダーに、この階層の *.py、PLAN.md、CMakeLists.txt と bench/{CMakeLists.txt,capacity.cpp} をコピーする。MSVC、CMake、llvm-objdump、Python 3.13、対象コミットを含む Git 履歴、リポジトリの benchmarks/attack・capacity、tools/first_block.py・widebank.py、tests/first_block*.cpp、research/framework を使用。ビルド・検査は各工程2並列以内で順に実行。

~~~powershell
python -B source.py
python -B inspect_code.py
python -B coff.py > coff.json
python -B proof.py
python -B test_lab.py
python -B prepare.py
~~~
