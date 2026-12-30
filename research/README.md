# 音響研究

研究の現在地は[再開メモ](../docs/RESUME.md)、実験の進め方は[試聴方針](../docs/rd07/listen-first.md)に記録しています。製品の演奏やビルドだけなら[ルートの手順](../README.md#ソースからビルド)で完結します。

## 最高音域の打音

[R161](experiments/phase161/README.md) では強打直後の約1 kHzの谷を調べた。MIDI 100〜108の26条件中、J には26件、開発用の実録には0件あった。近接した共鳴の片方を反転すると谷が消えたが、強調のしすぎと弱打の時間変化の悪化があり、製品への採用を見送った。

## 指の戻し方とダンパー

[R152・155・159](experiments/release152/README.md) では、打鍵の強さと離鍵時刻を変えずに、離す速さでダンパーを支える。全閉時刻と連打、レールを戻すタイミング、旧音源との照合、離鍵の聴き分けを記録した。

[R162](experiments/rail162/README.md) はペダルを戻す時刻が1標本変わったときの筐体音の飛びを抑えた。[R160](experiments/cantabile160/README.md) では《月光》の付点のつながりと低音の余韻を2通りの音源で比較した。

## 0.12.0 までの発音の比較

標準音源には [J](experiments/voicing07/integration.md) を使います。次の試作は研究専用です。差分は各記録に指定した親版の隔離コピーに1つずつ適用します。

| 調べたいこと | 比較と結論 |
| --- | --- |
| 調律のずれを単音だけで判断できるか | [R146〜153](experiments/octave147/README.md)で単音の第2部分音を実録に近づけた。オクターブを広げる代償が残り、標準版を維持した。 |
| 最高域の打音に同じ共鳴が続く影響 | [R154](experiments/impact154/README.md)の2つの共鳴をずらしても、原曲と等間隔の6打で木琴らしさが一貫して減る傾向は得られなかった。 |
| 最高域の出だしは何が強いか | [過渡振動の伝わり方](experiments/route107/README.md)と[機構音の強弱差](experiments/speed111/README.md)を分離。[初速に比例させる案](experiments/momentum115/README.md)は一部の単音に効いたが、曲と反復で好みを判定できなかった。 |
| Model D の実測図を減衰の目標にできるか | [G6 のスペクトル](experiments/figure109/README.md)は表示上限で減衰の形が変わる。図から正確な減衰率を求めることはできなかった。 |
| 弦の重さ・長さ・本数を変えたらどうなるか | [鋼線の寸法](experiments/scale122/README.md)は最高域で誤差が増え、[短い弦とフェルト](experiments/support128/README.md)では弱打の欠損が残った。[巻線の3本化](experiments/wound137/README.md)は低音の後半が弱くなった。 |
| 高音のダンパーはどこまで付けるか | [G6 まで制音する案](experiments/rail145/README.md)では鍵の戻りと室内の響きが残る。1台の区分をそのまま採用する判断を保留した。 |

## ファイルの置き場所

| 目的 | 場所 | 例 |
| --- | --- | --- |
| 実験を計画する | [docs/rd07/](../docs/rd07/README.md)・[experiments/](experiments) | [データの分割](../docs/rd07/plan.md)・[再打前の低音を調べる計画](experiments/carry60/plan.md) |
| モデルの試作を比較する | [experiments/](experiments)・[framework/](framework) | [試作と比較条件](experiments/carry60/model.py)・[C API の呼び出し](framework/native.py) |
| 係数や響板を設計する | [parameters/](parameters)・[soundboard/](soundboard) | [係数一覧](parameters/quantities.tsv)・[CUDA の響板計算](soundboard/plate.cu) |
| 解析方法を検査する | [research/tests/](tests) | [合成信号とライブラリの比較](tests/framework_analysis.py) |
| 音響を解析する | [tools/](tools) | [音響比較](tools/field_compare.py)・[聴取試験の準備](tools/eartrial.py) |
| 処理時間と出力を比較する | [benchmarks/](benchmarks) | [Windows の処理時間](benchmarks/performance.cpp)・[音源出力の照合](benchmarks/engine_grid.py) |
| 結果と採否を追う | [measurements/](measurements)・[実験ごとの記録](experiments) | [R60a の測定値](measurements/rd07/carry60-a.jsonl)・[結果と判断](experiments/carry60/README.md) |
| 連打の物理仮説を追試する | [R61 の接触モデル](experiments/unison61/README.md) | [同音弦の力と変位を分けた2案](measurements/unison61/results.json) |

新しい試作は `research/experiments/<テーマ>/` に条件、コード、結果の読み方をまとめます。製品への採用が決まった変更は [engine/](../engine) または [applications/](../applications) と[製品テスト](../tests/README.md)に反映します。

## 過去の実験を再現する

測定値や保存したスナップショットには、実行時のパスとハッシュが残っています。記録中の `measurements/`、`benchmarks/`、`tools/` は、現在のツリーではそれぞれ `research/` の下にあります。製品の譜面照合だけは [tests/moonlight_audit.py](../tests/moonlight_audit.py) にあります。

**当時の手順をそのまま実行する場合**は、実験記録にあるコミットを別の作業ツリーに展開します。下記はディレクトリ移行直前の構成を開く例です。実験ごとに指定された版がある場合は `$ref` を差し替えます。ローカルの録音、測定用の作業ファイル、ビルド済みバイナリは Git からは復元されません。

~~~powershell
$ref = '4984af6861e6958a0e67e70dbc145360eee7cd2c'
git worktree add --detach artifacts/before-research-move $ref
git -C artifacts/before-research-move status --short --branch
~~~

**過去の入力を照合する場合**は、現在のリポジトリ直下で次のコマンドを使えます。上の作業ツリーは不要です。履歴を含む Git リポジトリと Python を使います。

~~~powershell
python -B -X utf8 -m research.framework.source_bytes verify research/measurements/rd07/byte-map-6de8663.json
python -B -X utf8 -m research.framework.source_bytes verify research/measurements/rd07/byte-map-fbc7479.json
python -B -X utf8 -m research.experiments.archives artifacts/restored-variants
~~~

最初の2つは改行を含む[原本の照合](../docs/architecture/source-bytes.md)です。最後のコマンドは R25a・R25b・R26b・R26c の試作を、当時のコミットと[保存した差分](measurements/rd07/legacy-variants.json)から未使用の出力先に復元して照合します。元の測定値を更新する操作はありません。

## 分析テストを実行する

Windows x64 でリポジトリ直下から実行します。Python 3.13 の新規環境には [固定した依存バージョン](requirements-win-py313.txt)を使います。既存の研究環境があれば環境作成とインストールは省略できます。

~~~powershell
uv venv --python 3.13 artifacts/research-env
$py = (Resolve-Path artifacts/research-env/Scripts/python.exe).Path
uv pip install --python $py -r research/requirements-win-py313.txt
~~~

~~~powershell
cmake --preset verify
cmake --build --preset verify -j 6
$py = (Resolve-Path artifacts/research-env/Scripts/python.exe).Path
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:ATELIER_LIBRARY = (Resolve-Path build-verify/Release/atelier_engine.dll).Path
$env:ATELIER_CLI = (Resolve-Path build-verify/Release/atelier.exe).Path
& $py -B -X utf8 -m unittest discover -s research/tests -p '*_analysis.py' -v
~~~

DLL と CLI の指定を省くと一部の検査がスキップされます。実録音を使う比較は[実験環境と記録方法](../docs/architecture/research.md)に従い、開発用と最終評価用のデータを分けます。

## 性能や物理量を測る

- Windows の処理時間を調べるには `cmake --preset benchmarks`、`cmake --build --preset benchmarks` の順で実行します。`build-benchmarks/Release` に `perf.exe` と `fastaction.exe` ができます。
- 係数を検査する場合は `cmake -S research -B build-research`、`cmake --build build-research --config Release --target coefficients` を使います。研究用プログラムは配布対象に含まれません。
- 旧手順を再現するときは記録にあるコミットを使います。[入力バイトの復元](../docs/architecture/source-bytes.md)と[実験結果の照合](reproduce.py)は目的が異なります。大きな作業ファイルは `artifacts/` に置き、再試行ごとに新しい出力先を選びます。
