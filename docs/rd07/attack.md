# R31p　打鍵直後の処理を分離後の音源に移植

**統合試験に進めた。最終採用は [R31q](attack-confirm.md) で検証する。** 比較元は R32 の 28792b5。候補の主弦ファイルは SHA-256 `23021529c951f463fa026ac76de577edcaee89a10293f92e7c93aaf686f21c35`。3433956 は同じ内容を載せた検証用コミット。旧 [R31](first-block.md) と測定を合算していない。

## 処理の差

- 8レーンの打弦中に限り、開放が確実で平滑化中の損失がどちらもゼロなら、制音の計算を省く。ダンパー落下時刻は更新する。残留損失、開放を保証しない入力、4レーンには従来の計算を使う。
- 打弦対象の弦に渡す重みを一度判定し、すべて厳密に1なら、変位をそのまま合算する。シフトで異なる重みが必要なときは予測、励振、再投影すべてで反映する。接触式と反復回数の制限、部分音、ペダルと共鳴弦の扱いは同じ。
- 18条件の通常出力、主弦直接測定2種の計54件で波形・直接測定の鍵ごとの力の列を照合。36件の境界検査を追加。[照合記録](../../research/measurements/rd07/attack-proof.json)。分割をまたぐ各鍵の発生サンプル番号を個別に検証する機能はない。

## 計時と訂正

[事前計画](attack-plan.md)。2026-12-26 22:42:15～22:43:59 UTC。Windows x64、MSVC Release、96 kHz。432プロセス、計3,024回。12対ごとにプロセスの最初の1回を外した6回の中央値を比較し、超過と分布には初回を含めた。入力の変更はなく、独立した計時区間を用意した。

|項目|観測|
|---|---|
|打鍵と初回描画のスレッドサイクル|対の中央値は全18条件で −10.913～−3.237%。通常12条件すべてで第3四分位も負|
|1,152～4,991フレーム|対の中央値 −1.536～+0.631%。事前の上限 +3% 以内|
|全条件の超過合計|1,049→834回。候補の9条件では各84回すべて超過|
|最大時間|5条件で増加。88鍵・192フレームの強打シフト再打は2,826.5→3,464.5 µs|
|64鍵・64フレームの初打|10→3回超過。ただし2対は候補の初回だけが超過|

当初の[報告](../../research/measurements/rd07/attack-results.json)で `tail_cycles` は4,992～6,143フレームの正しい値だが、計画区間の1,152～4,991フレームを収録していなかった。[独立再集計](attack-review.md)で検出し、[生の計時列](../../research/measurements/rd07/attack-capture)の8列目と10列目（0始まり）から[両方の集計](../../research/measurements/rd07/attack-recount.json)を保存した。計画区間に力がゼロの接触予測も残る。今後の計測器は schema 2 で `transition_cycles` と `tail_cycles` を別々に返す。

## 回帰検査

3433956 と同一の主弦を組み込んだ作業ツリーで Windows 24件、Ubuntu 20件、Python 291件が成功。SDK の単体と外部消費者は双方の OS で3件と1件が成功。全鍵4,928バッファー、68,080,320フレームと9組の WAV・MIDI を R32 と照合し差なし。R16 の4・8レーン検査も通過。手元の実行記録は `artifacts/architecture/p31`。この一致は対象入力と同じビルド構成に限る。

## 再現

[独立集計器](../../research/benchmarks/attack/recount.py) は保存した原本を Python 標準ライブラリで照合する。チェックを有効にして実行する。元の計測器一式は 4dc9542。元のスクリプトのハッシュを含む記録は新しい計測と分ける。

~~~powershell
python -B research/benchmarks/attack/recount.py research/measurements/rd07
$py = 'artifacts/research-env/Scripts/python.exe'
$tool = 'research/benchmarks/attack/replay.py'
$d = 'artifacts/rd07/r31-new'
& $py -B $tool build "$d/base" 28792b5
& $py -B $tool build "$d/candidate" 28792b5 --r31
$shared = @("$d/base", "$d/candidate", "$d/proof.json")
& $py -B $tool proof @shared
& $py -B $tool record @shared "$d/formal" --seed 3109 --count 7 --repeats 12
& $py -B $tool report @shared "$d/formal" "$d/summary.json"
~~~

各段階は正常終了後に次へ進む。`record` 中に他の試験や転送を行わない。
