# R41e　現行版での初回の反復と打点予測の負荷

[固定した条件](first-step-cost-plan.md)・[通常 C ABI の比較](first-step-abi.md)・[集計](../../research/measurements/rd07/first-step-cost.json)・[出力照合](../../research/measurements/rd07/first-step-cost-proof.json)・[圧縮した計時原本](../../research/measurements/rd07/first-step-cost-raw)

**local は通常12条件の全てで短縮し、サイクル変化の中央値は −3.262%。** 選抜条件を通過したのは first、refresh、local。最も一貫した local を先に実機相当のバッファー試験へ進め、局所的な first を第二候補に残す。通常の期限超過は local で298回から262回へ減ったが、全体の必要性能には届かない。

Windows x64、MSVC Release、AVX2、96 kHz。起動ごとに7回、各条件で左右各8起動。対の処理順は半数ずつ逆にしてから全体を混ぜた。通常は初打と再打の合計12条件、シフト強打は6条件。64・88鍵、32・64・192フレーム。各起動の2～7回目の中央値を取り、対ごとの百分率変化の中央値を条件ごとに計算してから条件をまとめた。超過数には初回を含む。計測区間は打鍵と先頭バッファーの合計で、コール間の待ち時間や実機の音切れは判定しない。

|版|通常の短縮条件|通常サイクル|通常時間|通常の超過 / 672|シフト強打サイクル|シフト強打の超過 / 336|
|---|---:|---:|---:|---:|---:|---:|
|自己対照|8/12|-0.165%|-0.148%|317→317|-0.679%|292→288|
|first|11/12|-2.394%|-2.119%|292→261|-1.525%|283→283|
|predict|9/12|-0.608%|-0.588%|300→310|-1.940%|287→284|
|refresh|11/12|-2.198%|-2.087%|298→282|-4.046%|284→284|
|local|12/12|-3.262%|-3.281%|298→262|-4.486%|287→282|

自己対照は同じ実行物の2起動。first は初回の反復を取り出す。predict は打点の予測を繰り越し、描画区間のたびに更新する。refresh は前2つを併用。local はさらに予測状態の寿命を描画ループに限定する。旧 both は既存の同値性検査で失敗しており候補に含めていない。

## 条件別の点検

|版|通常の親先行|通常の候補先行|順序で符号反転|全18条件中の最大変化|中間の最大変化|末尾の最大変化|
|---|---:|---:|---:|---:|---:|---:|
|自己対照|-0.461%|+0.056%|9/18|+0.813%|+1.180%|+1.114%|
|first|-2.641%|-2.041%|2/18|+0.134%|+1.246%|+1.417%|
|predict|-0.465%|-0.748%|5/18|+2.641%|+1.846%|+2.352%|
|refresh|-2.321%|-2.092%|1/18|+0.058%|+1.445%|+2.941%|
|local|-3.247%|-3.445%|1/18|-1.877%|+0.980%|+1.169%|

表の変化率はサイクル数。中間は1,152～4,991フレーム、末尾は4,992～6,143フレーム。自己対照も順序で9条件の符号が変わる。起動の種別を超えた個々の結果の差に過度な意味を持たせない。

- local の通常初打で −3.204%、通常再打で −3.280%。全18条件で経過時間の変化率中央値も負。別々に測った first と refresh との直接対ではない。local と比較した親の最大3,442.9 µs、local の最大3,566.6 µs。64鍵の初打64・192フレーム、再打64フレームの超過はそれぞれ1→2件。最悪値や全ての区間での短縮を主張しない。
- first の通常初打は −2.732%、再打は −2.394%。64鍵の初打64・192フレームが0→2、0→1件。refresh はシフト強打64鍵32フレームで末尾のサイクル数が +2.941% と上限に近い。64鍵の初打64フレーム、再打32フレームが各1件増えた。
- predict は短縮数と中央値の両方で未達。通常の88鍵再打192フレームでは経過時間 +1.34%、超過17→25件で8対の過半数で増えた。時間が +3% を超えた条件は全案で0。超過が増えた個々の組や起動順ごとの変化は[集計](../../research/measurements/rd07/first-step-cost.json)の cases に保持。

05:06:22～05:12:10 UTC。1,440起動、10,080観測の検算で、全条件の対ごとの変化率とセル別の期限超過が一致した。18条件の全出力、主弦出力、接触履歴、3レート×2幅×6分割は別の事前検査で比較した。

## 再現

[別の集計器](../../research/benchmarks/attack/screen/recount.py)でバイナリを起動せずに再検算できる。Python と NumPy を使い、圧縮前の原本ハッシュ、対の割付けとバイナリ・波形識別子の一致、経過時間とサイクル、超過数、選抜判定を確認する。これは当時の出力波形の再生成を含まない。

~~~powershell
$p = 'artifacts/research-env/Scripts/python.exe'
$b = 'research/benchmarks/attack/screen'
$m = 'research/measurements/rd07/first-step-cost'
& $p -B -X utf8 "$b/recount.py" "$m-raw" "$m.json"
if ($LASTEXITCODE) { throw 'recount' }
& $p -B -X utf8 "$b/test_cost.py"
~~~

新規試行では R41d の元の Windows・Ubuntu 資料およびビルド記録が必要。専用計時は並行作業・ビルド・転送停止後だけ。対象試行 e1 には再実行しない。全て未使用の場所を指定し、各コマンドの成功を確認してから進む。

~~~powershell
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$d = 'artifacts/rd07/contract41/newTrial'
foreach ($stage in 'build','proof','check') {
    & $p -B -X utf8 "$b/prepare.py" $stage $d
    if ($LASTEXITCODE) { throw $stage }
}
& $p -B -X utf8 "$b/trial.py" record $d "$d/sample1" --exclusive
if ($LASTEXITCODE) { throw 'record' }
foreach ($stage in 'replay','verify') {
    & $p -B -X utf8 "$b/trial.py" $stage $d "$d/sample1"
    if ($LASTEXITCODE) { throw $stage }
}
~~~

e1 は事前検査の SHA-256 が `fd9fda0d1cd9e862c248542c25dfd9cee7f2e58ad166b7dbe22492774cdbfead`。計時は sample1。初打に続くバッファーの負荷を扱う [R39u](link-trial.md)、強弱を変えると追加計算のある [R46b](../../research/benchmarks/attack/cost46/README.md) とこの結果を合算しない。
