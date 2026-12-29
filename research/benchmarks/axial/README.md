# R34 軸振動の読み出しを変えた AVX2 実験

**両案とも選抜せず終了。** R31p に対する主3条件の変化率は multi +1.16290%、all +1.66922%。主3条件では基準を含む全案で、打鍵と初回 render の合計が warm 108/108 回で予算を超えた。単一機の短い比較で、原因の特定や他機種への一般化はできない。confirm・guard・long は未計測。

[正式結果](../../measurements/rd07/axial/snapshot/RESULTS.md) · [事前計画](../../measurements/rd07/axial/snapshot/evidence/README.md) · [原案](../../measurements/rd07/axial/snapshot/IDEA.md)

## 生記録の照合

リポジトリ直下、Python 3.13 標準ライブラリで実行する。スナップショット内のコマンドや絶対パスは当時の記録。移設後の入口は次の2つで、いずれも計時、音声再生、ネイティブビルドを行わない。

~~~powershell
python -B research/benchmarks/axial/audit.py
python -B research/benchmarks/axial/audit.py --sources
~~~

通常実行は一時領域に元の相対配置を復元し、可搬版の SHA-256 一覧、計画、全順列、波形ハッシュの記録を検査する。screen・band の raw.jsonl は各54プロセス × 7反復 × 193時計値。元の audit.py で warm combined を独立集計し、STOP を出力する。さらに実行物を必要とする run.ready() だけを保存済み出力ハッシュに差し替え、元の run.report で cold と warm の全区間を再計算する。移設時に両 report.json 各36行の全バイト一致と人工入力による mock_check.py の合格を確認した。

--sources は同じ検査に加え、Git 履歴 28792b5 の engine を git archive で取り出す。可搬版 build.py を CMake の直前まで実行し、replay.r31_edits() と first-block.json による R31p 再構成、両案のパッチ、全3案の engine と生成ソースの SHA-256 を manifest.json と照合した。元の build.py は evidence 内に残した。可搬版は旧 port31 作業ツリーへの依存だけを base/manifest.json との照合に変更している。

## 別領域での再構築

[旧配置の作業ツリーを用意](../../README.md#過去の実験を再現する)してから、現在のリポジトリ直下で実行する。移行直前の 4984af6 は両実験の固定依存に一致する。既定の作業ツリーは `artifacts/before-research-move`。別の場所を使う場合は `--stage <作業ツリー>` でそのパスを渡す。固定依存に差があれば展開前に停止する。

~~~powershell
$lab = python -B research/benchmarks/axial/audit.py --stage
if ($LASTEXITCODE -ne 0) { throw "R34 staging failed" }
Push-Location -LiteralPath $lab
try {
    python -B build.py
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
    python -B inspect_code.py
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
    python -B proof.py
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
    python -B run.py prepare
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
    python -B mock_check.py
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
} finally { Pop-Location }
~~~

--stage は旧配置の作業ツリー内の artifacts/rd07/r34-<一意名> に入力だけを置く。履歴、Windows x64、AVX2、MSVC 19.52、Visual Studio 18 2026、CMake、llvm-objdump が必要。各工程で失敗した場合はそこで中止し、再試行は新しい領域から始める。正式計時には別途専用枠が必要。移設時は一時コピーで展開と人工入力の動作を確認し、再コンパイル・再計時はしていない。

## 保存範囲

- [archive.json](../../measurements/rd07/axial/archive.json) は元 ZIP のハッシュ、固定依存、移設した snapshot のハッシュ一覧。Git の改行変換を snapshot 内だけ解除。署名はない。R39 と共用の lab_archive.py は依存先が変わった場合、監査時のみ git show 00582a0 から当該ファイルを取得する。--stage は旧配置の作業ツリー内で照合する。
- 移設時に元 ZIP の32項目とハッシュ一覧を可搬フォルダーと照合。ローカル原本の run.ready() は12条件を返し、旧 port31 の全 engine、各 manifest の生成物、計測器、CMakeCache.txt も保存ハッシュと一致した。
- 実行ファイル、ライブラリ、obj、逆アセンブル全文、ビルド領域は同梱していない。保存された PCM・接触・内部状態のハッシュから元の波形や状態の全バイトは復元できない。実行時の時計の真正性や未記録の試行の有無も検証できない。
