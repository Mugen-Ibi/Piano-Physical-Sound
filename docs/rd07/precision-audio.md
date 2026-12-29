# R38h　打点の計算精度と開発録音での誤差

**D1・D3・F1・F3 の統合を保留し、R31p を維持する。** 弦の状態を倍精度で保持しても、グランドの強弱幅と Iowa の5窓平均 ERB の誤差は全案で事前上限を超えて悪化した。[事前計画](precision-audio-plan.md)・[全測定値](../../research/measurements/rd07/precision-audio.json)・[測定コード](../../research/experiments/coupled/precision_audio/audio.py)・[集計コード](../../research/experiments/coupled/precision_audio/report.py)。

## 同じ打鍵を測った範囲

[R38e〜g](precision-result.md)の D は弦とハンマーの機械状態・演算・荷重を倍精度で保持し、F は適用荷重だけを単精度に丸めた。材料1は弾性エネルギーの割線、3はフェルトの履歴を含む。[R38d](coupled-engine.md)の A1・A3 と同じ打鍵設定、放射経路、接触終了規則を使用。旧方式の補正や音量は調整していない。

- 検証済みの観測器・入力・DLL の対応を保存記録から再構成した。各案の SSE2・AVX2 で単発3,432件、通常再打792件、短間隔再打396件の違反は0。両幅の記録が一致したため件数は片幅で示す。出力を異なる長さに区切った216比較も各案で一括出力と一致した。M・H の違反は前報に残る。
- 既知の MAPS ENSTDkCl NO 開発90件と蓋全開グランド B1 の880件。48 kHz、AVX2、既定設定。R37d の実録と無変更合成の起点を固定。MAPS は打鍵後620 ms、グランドは3秒。S・K との照合だけグランドも冒頭620 msで再計算した。感度検査には MAPS 12%、グランド6%の代替起点を使用した。
- R31p から再ビルドした対照の全970打で、R38d の左右浮動小数点波形の SHA-256 と全測定値、R37d の共通の音響特徴量が一致。R37d の照合は特徴量が対象で、保存した波形との照合は R38d を使った。

## 強い打鍵と弱い打鍵の差

グランドは同鍵の指令111と12の88組、MAPS は同鍵・同ペダルの F と P の20組。初動後20〜200 msの音量と2 kHz以上の割合について、強−弱の差を求めてから実録との差の絶対値を取り、組別の中央値を比較した。ERB は40帯域の組成変化の誤差絶対値を帯域間で平均し、組別に中央値を取った。単位は dB。末尾は対照より音量と高域割合がともに改善／ともに悪化した組数。

|録音群と案|音量|高域割合|ERB|両改善／両悪化|
|---|---:|---:|---:|---:|
|グランド 対照|11.144|12.353|7.640|—|
|グランド D1|11.283|12.958|7.770|20／45|
|グランド D3|11.304|13.020|7.784|3／59|
|グランド F1|11.283|12.958|7.770|20／45|
|グランド F3|11.304|13.020|7.784|3／59|
|MAPS 対照|10.637|7.631|5.071|—|
|MAPS D1|10.623|7.498|5.181|4／8|
|MAPS D3|10.725|7.506|5.163|0／14|
|MAPS F1|10.623|7.498|5.181|4／8|
|MAPS F3|10.725|7.506|5.163|0／14|

グランドでは音量の誤差が +0.139〜+0.160 dB、高域割合が +0.605〜+0.668 dB 増え、双方とも上限 +0.10 dB を超えた。MAPS はどちらも上限内だが、全案で両悪化が両改善より多い。高音域76〜108の初動0〜20 msの絶対レベルの強弱幅は、誤差の変化がグランド −0.337〜−0.195 dB、MAPS +0.048〜+0.0625 dB で、R40c の +0.50 dB 警報はなかった。

グランドの隣接792組に音量逆転はなく、実録と全案で共通。対照からの基音近くの卓越周波数のずれは全880打で最大0.052セント未満、850〜1,050 msの相対レベルのずれは最大0.437 dB未満。波形の絶対ピークが0.999以上の例は両群ともなかった。

### 同じ材料で精度だけを変えたとき

次は各打鍵での**合成同士**の差の絶対値の最大（dB）。材料1と3は別々に集計し、表は両方を覆う上限を切り上げて示した。いずれの比較でも同一波形ハッシュは0件だった。

|録音群|比較|本体音量|高域割合|
|---|---|---:|---:|
|グランド|D・F と A|0.001161|0.000389|
|グランド|F と D|0.00000643|0.0000807|
|MAPS|D・F と A|0.001063|0.000236|
|MAPS|F と D|0.00000311|0.0000388|

荷重を丸めた場合と倍精度で適用した場合で本体の音量差は小さく、R38d のグランドで観察した悪化が残った。この値から聴き分けの可否は判断できない。

JSON は `primary` に丸め前の判定、`absolute_impulse` に初動、`dynamics` に中間指令56との比較、隣接差、音域・ペダル、最悪例、検出起点の感度、短い窓の S・K との比較を含む。順序は対照、D1、D3、F1、F3。強弱幅そのものの `delta` と隣接差では先頭に実録を置く。`synthetic` は合成同士の打鍵別の比較で、左辺から右辺を引いた差を集計した。重心はオクターブ、各自の起点は ms、ピークは線形振幅、卓越周波数はセント。

## Iowa と Plath

[R32](trim-plan.md)の開発個票と対照103件が完全一致した。機種ごとに対照から求めた単一の音量オフセットを全案で共有。下表は対照からの平均絶対誤差の変化量（dB）。正値が悪化、各列を独立に判定した。

|案|Iowa 音量|5窓 ERB|後期|Plath 音量|5窓 ERB|後期|
|---|---:|---:|---:|---:|---:|---:|
|D1|−0.02185|+0.18193|−0.04390|+0.06319|−0.00221|+0.00197|
|D3|+0.00111|+0.13374|−0.03667|+0.04482|+0.00191|+0.00342|
|F1|−0.02185|+0.18193|−0.04390|+0.06319|−0.00221|+0.00197|
|F3|+0.00111|+0.13374|−0.03667|+0.04482|+0.00191|+0.00342|

Iowa 44件では5窓平均 ERB が全案で +0.05 dB を超過した。Plath 59件は全案が基準内。音量 +0.10 dB、後期 +0.05 dB、20鍵以上の領域の音量 +0.20 dB を超えたものは両機種ともない。

## 従来の回帰試験との違い

Windows x64 Release の無変更 CTest は対照で24件中24件、4案で各22件成功した。4案とも以下の2件が失敗した。JUnit のメッセージは端末固有の絶対パスを除き `ctest.<案>.messages` に保存した。

- `hammer` は全案で `contact force left the root on a hard restrike`。MIDI 51、指令127、明るさ1.5、44.1 kHz、3,087標本間隔の第4打の2標本目で駒の荷重を0.48で割り、203.148 ± 1 N に収まるかを検査する。失敗で例外が発生し、このテスト中の後続の検査には進まない。
- `repertoire` は全案で既存の `moonlight-iii.piano` を `analyze` する際に、子プロセスの制限150秒に達して停止した。残る譜面の検査は未完了。並行負荷を統制していないため、この結果から実用時の速度や処理時間の差は判断できない。制限の延長や再実行による結果の置き換えはしていない。

[R38i の別検算](../../research/experiments/coupled/precision_restrike/README.md)では、同じ標本の逆算値は両幅で対照203.148 N、D1・F1 は287.209 N、D3・F3 は293.371 N だった。F3 は実座標での力残差も26.77 µN となり、20 µN を超えた。[R38f](precision-return-plan.md)は明るさ1の第2打を調べた。そこで通過した条件をこの第4打に一般化できない。

## 再現

Windows x64 の研究環境で、R38e〜g、R38d、R37d の記録と、利用可能な同じ開発録音を使う。録音・個票は再配布しない。以下は独立した作業先と未使用の台帳名を選ぶ例。対照がまだ存在しない場合だけ `instrument.variants` で同じ固定版をビルドする。再現用に R38e の作業先を変える場合は `audio` と `report` に同じ `--precision` を渡す。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$engines = 'artifacts/rd07/r38e/full1/engines'
$d = 'artifacts/rd07/r38h/replay'
$id = 'r38h-replay'
$m = 'research.experiments.coupled.precision_audio'
$names = 'control','D1','D3','F1','F3'
if (!(Test-Path "$engines/control")) {
  & $py -B -X utf8 -m research.experiments.coupled.instrument.variants $engines --names control --jobs 3
  if ($LASTEXITCODE) { throw 'control' }
}
& $py -B -X utf8 -m research.framework.regression $engines "$d/check" @names --jobs 3
# 失敗のある回帰試験は非ゼロで終了する。全案の result.json と失敗内容を確認して進む。
& $py -B -X utf8 -m "$m.audio" $d --jobs 2
if ($LASTEXITCODE) { throw 'audio' }
foreach ($name in $names) {
  & $py -B -X utf8 -m research.study run "$id-field-dev-$name" field dev "$engines/$name" --workers 2 --backend avx2
  if ($LASTEXITCODE) { throw "field $name" }
}
& $py -B -X utf8 -m "$m.report" $d $id "$d/study.json"
& $py -B -X utf8 -m unittest discover -s research/tests -p precision_audio_analysis.py
~~~

原記録では `$d` は `artifacts/rd07/r38h`、`$id` は `r38h1`。測定時は `audio --jobs 2 --share` で、回帰試験の残りが1件の間、または全案の試験完了後だけ次の打鍵を投入した。計時試験、聴感評価、独立録音による検証は行っていない。

## R38j　150秒の上限を維持した単独実行

[追試計画](timeout-plan.md)、[実行条件と全5件](../../research/measurements/rd07/precision-timeout.json)。2026-12-27 02:43:33 UTC から、開発データの取得、他の実験、ビルドを止め、元のテストが行った1譜面の解析だけを同じ環境で各1回実行した。対照は20.177秒で6,532打、20,664,219フレームを処理。ピーク −4.283 dBFS、RMS −29.544 dBFS、上限処理0フレーム、既存の解析値の検査を通過。D1、F1、F3、D3 はすべて150秒で打ち切り。プロセスの停止までにかかった付帯時間を完了までの所要時間として用いない。

他の実験と同時実行したことだけでは今回の時間切れを説明できない。実行順の影響、負荷の内訳、一般的な速度倍率は確定できない。音源の配布試験、残りの楽譜、往復動作、実時間音声出力はこの追試に含まれない。R38h の失敗は有効。次は[自由振動区間の計算](precision-tail-plan.md)を調べる。

~~~powershell
$p = 'artifacts/research-env/Scripts/python.exe'
$r = 'artifacts/rd07'
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = $env:PYTHONDONTWRITEBYTECODE = '1'
& $p -B -X utf8 -m research.experiments.coupled.timeout verify "$r/r38h/check" "$r/r38e/full1/engines" "$r/r38j/first"
~~~

集計の SHA-256 は `3f1b795c829272389d1373e4c70efc5a3c6bfd985b9d4213188a86d41975057b`。入力・プログラム・計画と全実行記録を再照合した。新しい試験では verify を check に替えて事前確認し、他の処理を止めた上で run と未使用の出力先および --exclusive を指定する。
