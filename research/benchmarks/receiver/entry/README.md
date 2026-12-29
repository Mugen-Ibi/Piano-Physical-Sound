# A10j　同じ DLL の4インスタンスと異なるビルドの2インスタンス

[A10i](../../../../docs/architecture/entry-plan.md) の終了後に [専用の費用試験](../../../../docs/architecture/entry-timing-plan.md) を実施する。コードは [配置と検査](prepare.py)、[呼出し](native.py)、[対応比較](report.py) の3つ。native は配置後の作業ディレクトリからだけ呼び出す。通常アプリケーションには計時用 DLL も設定用の関数も含めない。

~~~powershell
$p = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$b = 'research/benchmarks/receiver/entry'
$root = 'artifacts/architecture/entry/i1'
$target = 'artifacts/architecture/entry/next'
& $p -B -X utf8 "$b/test_entry.py"
if ($LASTEXITCODE) {throw 'test'}
& $p -B -X utf8 "$b/prepare.py" prepare $root $target
if ($LASTEXITCODE) {throw 'setup'}
& $p -B -X utf8 "$b/prepare.py" check $root $target
if ($LASTEXITCODE) {throw 'check'}
# 以下の計時は、ビルド・転送・他の測定を止めた専用枠に限る
& $p -B -X utf8 "$b/prepare.py" measure $root $target --exclusive
if ($LASTEXITCODE) {throw 'capture'}
& $p -B -X utf8 "$b/report.py" $root $target "$target/report"
if ($LASTEXITCODE) {throw 'report'}
& $p -B -X utf8 "$b/report.py" $root $target "$target/report" --verify
~~~

取得済みの専用記録を再検査するときは末尾の --verify のみを実行する。英数字の新規名を用意し、既存の作業先には再計時しない。

- 親は base と direct36。各親の下で P は親の通常版、E は省略を追加した通常版。D0・D1 と T0・T1 は同一 DLL で作成し、それぞれ省略を無効・有効とした4個。比較は左が対照、右が候補。自己対照の左右の名前に優劣の意味はない。
- 2つの原本は preflight と formal。毎回の入力ごとに独立に構築し、6個の引数と処理順を割り当てる。runs.jsonl の position から calls.bin を読む。各レコードは C++ の Sample（24バイト）で、経過 tick、サイクル各64 bit、実行 CPU、当該コールのイベント数各32 bit。空測定は empty.bin。いずれもリトルエンディアン整数。音声データはハッシュだけを残す。
- report/details でホスト時刻とサイクルの合算・各周・同周比較を入力と区間ごとに、report/summary.json で初打・再打・事前発音時の内訳、順序別超過純増と繰り返しの警報を確認できる。時間は µs。片側だけの期限超過を対応させた追加・解消件数は常に同じ試行と同じコールで数える。空計測だけは µs に変換する前の tick で示す。
