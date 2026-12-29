# R41d　打点予測と打弦計算の公開境界

**通常の音源で first、predict、refresh、local の4案が各環境の現行版 3433956 とビット一致した。** 実験用のソルバーや計装だけで判断していた [R41b](first-step-precision.md) に対して、演奏側から丸めを変更したときの問題が公開経路にもあることを確認した。打鍵の時点から予測値を保存する旧 both は棄却を維持する。

[条件と仮説](first-step-abi-plan.md)・[Windows の測定記録](../../research/measurements/rd07/first-step-abi-win.json)・[Ubuntu の測定記録](../../research/measurements/rd07/first-step-abi-linux.json)・[試作](../../research/benchmarks/attack/contract/models.py)・[ホスト](../../research/benchmarks/host/contract.cpp)・[検算器](../../research/benchmarks/host/signals.py)

## 範囲

Windows x64 と同一機の Ubuntu x86-64（WSL2）。Release の通常共有ライブラリを一つずつホストへロード。両環境で各案について次の全呼出しの入力、公開状態、左右出力を同一環境・同じ SIMD 幅の現行版と照合。自己対照も一致した。表は SSE2 と AVX2 を合わせた1版・1環境あたりの数。

|試験|履歴|呼出し|イベント|ステレオフレーム|
|---|---:|---:|---:|---:|
|丸めと FTZ、DAZ の切替|1,024|8,192|36,864|486,400|
|時刻付きの打鍵、ペダルと変更|336|13,440|109,368|1,376,592|
|全鍵、全指令の再打から減衰まで|8|4,268|91,160|1,918,912|
|合計|1,368|25,900|237,392|3,781,904|

追加の A05 は Windows のみで各4,928バッファー、68,080,320フレームを照合し差0。Ubuntu の当該環境は NumPy 未導入のため A05 の結果はない。C ABI の検査は両側で実施した。

## 差が生じる条件を検出できたか

陽性対照の both は丸めを変えたときに以下の呼出しで左右出力の少なくとも1ビットが異なった。各セルの分母は1,536。固定時と FTZ・DAZ だけを変えた時は差0。全環境で公開状態の差0。例外ステータスや全内部モードの同一性は検査に含めない。

|環境|SSE2 打鍵後|SSE2 接触中|AVX2 打鍵後|AVX2 接触中|
|---|---:|---:|---:|---:|
|Windows|592|576|624|576|
|Ubuntu|608|576|608|576|

前回の[時間比較](first-step.md)の親は隔離版 9508a84。丸め変更に対応した案と現行版で計り直すまで、その結果を現行版に適用しない。Windows と Ubuntu での相互一致、録音との近さ、音質改善はこの結果から判断できない。[べき乗の相違](contact-environments.md)と[反復の制限](../../research/benchmarks/attack/power/README.md)は別に追う。

## 再現

f4bcb2c の測定器を使用。Windows は下記の順。Ubuntu では同じリポジトリで python3 と Ninja を使用。原本の `win1`、`linux1` では最後の verify だけを実行する。失敗時はそこで中止する。

~~~powershell
$p = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$d = 'artifacts/rd07/contract41/next'
$b = 'research/benchmarks/attack/contract'
& $p -B -X utf8 "$b/test_contract.py"
& $p -B -X utf8 "$b/models.py" "$d/engines"
& $p -B -X utf8 "$b/proof.py" record "$d/engines" "$d/run"
& $p -B -X utf8 "$b/proof.py" verify "$d/engines" "$d/run"
~~~
