# R39 SSE2 の分岐を変えた実験

**shared を統合試験候補に選抜。** 64鍵初回と88鍵定常の時間変化率を等重みで平均すると、選抜時は lean −4.86038%、shared −7.57417%、追試の shared は −7.54805%。追試の64鍵初回は両版とも96/96回が予算超過。強制 SSE2 の単一機試験であり、AVX2 の速度、旧世代機、実機再生、製品採用は判定していない。

[事前計画](../../measurements/rd07/sse/snapshot/PLAN.md) · [構築記録](../../measurements/rd07/sse/snapshot/README.md) · [正式結果](../../measurements/rd07/sse/snapshot/RESULTS.md) · [独立レビュー](../../measurements/rd07/sse/snapshot/review/REVIEW.md) · [独立集計の出力](../../measurements/rd07/sse/snapshot/review/result.txt)

## 生記録の照合

リポジトリ直下で Python 3.13 標準ライブラリを使用する。最適化オプション -O は使わない。snapshot 内の手順は計測当時の記録であり、移設後は次の入口を使う。

~~~powershell
python -B research/benchmarks/sse/audit.py
python -B research/benchmarks/sse/audit.py --sources
~~~

通常実行は一時領域に元の相対配置を復元する。各 trial-*/raw.bin.xz を展開し、元 ZIP の SHA256.json、ready.json、plan.json、done.json、譜面と記録された PCM ハッシュを照合する。元の formal.report で runs.jsonl と raw.bin を読み、screen 126対・235,008呼出と shared 312対・528,384呼出の全 report.json を再生成する。移設時に両報告の全バイト一致と人工入力の test_lab.py の合格を確認した。新しい計時・再生・ネイティブビルドは行わない。

独立レビューは保存した check.py から exe 照合と末尾のソース・COFF 検査を外した一時コピーを実行する。exe の識別子は ZIP 内のハッシュと照合する。別実装の超過数、順序別変化、p99 の補間と順位法など、result.txt の末尾3行を除く全出力が一致した。末尾3行はローカル原本でのみ再検査した。

--sources は Git 履歴 3433956 の engine を git archive で取り出し、source.py を CMake の直前まで実行する。base、lean、shared の全 engine と生成ソースを各 manifest.json と照合した。依存先は [R34 共通処理](../axial/lab_archive.py) が検査し、作業ツリーに差があれば監査時だけ git show 00582a0 で復元する。

## 別領域での再構築

[旧配置の作業ツリーを用意](../../README.md#過去の実験を再現する)してから、現在のリポジトリ直下で実行する。移行直前の 4984af6 は両実験の固定依存に一致する。既定の作業ツリーは `artifacts/before-research-move`。別の場所を使う場合は `--stage <作業ツリー>` でそのパスを渡す。固定依存に差があれば展開前に停止する。

~~~powershell
$lab = python -B research/benchmarks/sse/audit.py --stage
if ($LASTEXITCODE -ne 0) { throw "R39 staging failed" }
Push-Location -LiteralPath $lab
try {
    python -B source.py
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
    python -B inspect_code.py
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
    python -B coff.py > coff.json
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
    python -B proof.py
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
    python -B test_lab.py
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
    python -B prepare.py
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
    python -B layout.py > layout.json
    if ($LASTEXITCODE -ne 0) { throw "Command failed" }
} finally { Pop-Location }
~~~

--stage は旧配置の作業ツリーの依存先が一致した場合だけ、その中の artifacts/rd07/r39-<一意名> に新規展開する。Windows x64、AVX2、MSVC 19.52、Visual Studio 18 2026、CMake、llvm-objdump、対象履歴が必要。各工程で失敗した場合はそこで中止し、再試行は新しい領域から始める。正式計時は別途専用枠が必要。移設時は一時コピーで展開と人工入力の動作を確認し、再コンパイル・再計時はしていない。

## 保存範囲

- [archive.json](../../measurements/rd07/sse/archive.json) に元 ZIP のハッシュ、依存12ファイル、除外4項目、移設した snapshot のハッシュを記録。元 ZIP 内の RESULTS.md と capacity.cpp の重複は展開時だけ復元する。raw.bin 計26,566,656バイトは可逆圧縮して計1,991,244バイト。Git の改行変換は snapshot 内だけ解除。署名はない。
- 移設時は元 ZIP の65項目を検査し、容量計 exe 3個と capacity.obj を含めローカル原本と照合した。原本の formal.ready() は4条件を返し、各 manifest の生成物、CMakeCache.txt、独立レビューの COFF 検査を含む全出力も一致した。
- 元 ZIP の上記4実行物は除外。元々 ZIP にない無時計版・検証用 exe、strings.obj、untimed.obj、静的ライブラリ、ビルド領域も含めていない。実行物やリンク配置の再確認には原本が必要。記録にない波形・状態の全バイト、時計の真正性、未記録の試行の有無は検証できない。
