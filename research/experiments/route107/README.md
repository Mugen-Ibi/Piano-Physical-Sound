# R107　基音の過渡振動を局所にだけ残すとどうなるか

**マスク6は不採用。** 基音付近の短い過渡振動 T を分布響板と受動弦から除くと、鍵100〜108の強打で BiVib B1 の誤差が減り、Plath では増えた。[事前計画](plan.md)の「両群で改善」を満たさず、開始点を前後2 msずらしても結論は変わらなかった。

## 開発録音との比較

基音帯の0〜8、8〜25、25〜60 msを同じ打鍵の60〜120 msに対する比に直し、録音との絶対誤差を3窓、次いで打鍵で平均した。表は基音振幅12%を起点とした強打（指令91以上）の結果。合成側は製品 J の開始点を共用した。

|鍵100〜108|打数|J（dB）|マスク6（dB）|誤差が減った打数|120〜400 msの基音の変化（dB）|
|---|---:|---:|---:|---:|---:|
|BiVib B1|18|5.720|5.607|14|+0.008|
|Plath|6|5.488|5.617|2|+0.078|
|Iowa（参考）|2|4.289|4.454|1|+0.194|

末列は合成音自体のレベル差（6−J）。B1では最初の3窓の基音が平均0.185 dB下がり、後半の変化は小さい。B1の鍵89〜99の強打は4.922→4.931 dB、鍵100〜108の指令91未満は5.606→5.494 dB。録音群間で楽器や収音条件が異なる。持続や聴感の改善は確認していない。

## 波形の干渉

合成した鍵・速度の224組を各1票とし、Jと同じ窓でマスク6の帯域レベルからJを引いた。以下は録音との誤差を含まない。

|MIDI|指令|組数|基音 0〜8 ms|基音 8〜25 ms|810〜1120 Hz 0〜8 ms|810〜1120 Hz 8〜25 ms|
|---|---|---:|---:|---:|---:|---:|
|89〜99|<91|92|−0.240|−0.110|−0.217|+0.054|
|89〜99|≥91|32|−0.216|−0.103|−0.160|+0.034|
|100〜108|<91|74|−0.243|−0.225|−0.314|+0.111|
|100〜108|≥91|26|−0.185|−0.215|−0.220|+0.061|

鍵100〜108の強打26組では、最初の8 msの基音が17組で低下し、9組で上昇した。除いた波を B = J − J6 とすると、失われるパワーは B 自身のパワーと交差項 2Re⟨B,J6⟩ の和。Jを100としたとき、指令100の鍵103では 4.072 + 23.021（−1.372 dB）、鍵108では 10.366 − 35.047（+0.958 dB）。分布響板と局所の交差項だけでそれぞれ +13.401、−29.365 を占めた。

810〜1120 Hzは26組全てで最初の窓は低下し、次の窓は上昇した。分布響板と近接打撃8の交差項も全組で正から負へ変わった。近接打撃8を分離した強弱比較は [R111](../speed111/README.md) に続く。

## 再現

[研究環境](../../README.md)でリポジトリ直下から実行する。製品 J（再現用に `v0.11.0`、`e713574` を使用）と、同じソースの独立した作業用コピーに [routes.patch](routes.patch) だけを適用した診断版を、それぞれ `cmake --preset verify`、`cmake --build --preset verify` で用意する。例では製品のビルド先を `build-verify`、診断用コピーを `artifacts/experiments/route107-src` とする。出力先は毎回新しくする。

`--root` は [V07](../voicing07/reproduce.md) の開発資料を持つルート。対象は `build-grand/ref/plath`、`build/reference` のIowa、`build-rd-ref/bivib/open` のB1のうち鍵89〜108に限る。録音は同梱しない。合成時にもIowaの一覧を使う。既存の合成結果だけで干渉を調べる場合は `cross` だけを実行できる。

~~~powershell
$py = (Resolve-Path artifacts/research-env/Scripts/python.exe).Path
$env:OPENBLAS_NUM_THREADS = $env:MKL_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$j = 'build-verify/Release/atelier_engine.dll'
$probe = 'artifacts/experiments/route107-src/build-verify/Release/atelier_engine.dll'
$out = 'artifacts/experiments/route107'
New-Item -ItemType Directory -Path $out | Out-Null
foreach ($backend in 'auto','sse2') {
    & $py -B -X utf8 -m research.experiments.route107.simulate $j $probe "$out/$backend" --root . --backend $backend
    & $py -B -X utf8 -m research.experiments.route107.initial "$out/$backend" --root . > "$out/analysis-$backend.txt"
}
& $py -B -X utf8 -m research.experiments.route107.cross "$out/auto" > "$out/cross-auto.txt"
~~~

`simulate` は48 kHzステレオで製品（−1）と診断版を別プロセスで収録する。診断版の `R107_OMIT` はビット和で、1・2・4がTの局所・分布響板・受動弦、8・16・32が近接の打撃・低域・中域を除く。64は制限前の出力。例えば `72.npz` は近接打撃8を除いた制限前の波形。`initial` の `mae` は表の主指標、`early`・`late` は±2 ms、`peak` は各波形の全帯域12%による頭出し、`d120` は末列に対応する。

当時の `auto` はAVX2。SSE2でも表1の丸め値は同じ。両経路でマスク0は単音、再打を含む和音、全鍵強打の全標本がそれぞれ製品と一致し、制限処理の再計算誤差は0だった。`cross` では単音の0と6がともに制限前後で一致し、単独除外から再構成したパワーと直接測定のずれは最大0.000096ポイントだった。
