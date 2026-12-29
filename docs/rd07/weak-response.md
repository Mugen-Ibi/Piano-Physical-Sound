# R44b　弱打のハンマー初速と整音の分離

[固定計画](weak-response-plan.md)　[再計算可能な集計](../../research/measurements/rd07/weak-response.json)　[独立再集計](../../research/experiments/velocity/weak_peer/README.md)

R31p（3433956）の弱打に対して、打弦の仕事の増分と弱打の高域を抑える整音の効果を分離した。使った実録は仮説の作成にも使った既知の開発群。すべての判定は同じ録音・同じ窓で行い、ゲインを再調整していない。

## 作用の違い

- control は現行版。shift は [R40c](velocity-coupling.md) のソフトペダルの仕事比を使う。ソフトペダルを踏まなければ control と shift は一致する。
- shift を起点に、edge は整音の弱打項を外す。curve は初速の補正でフェルトのべき指数から計算する係数を二次にする。joint はその両方を使う。各案の式と出典は[実装](../../research/experiments/velocity/weak/models.py)と固定計画を参照。仕事の補正は仮説であり、実測によるフェルトの構成則には数えない。
- 無踏み・幅100%の全88鍵、指令1～127で、初速は1,969条件、整音は2,728条件が変わった。補正した仕事の無次元勾配の理論下限は約0.583。打鍵幅、べき指数、整音と力学の独立性を[係数から再計算](../../research/experiments/velocity/weak/checks.py)した。

## 音響比較

同鍵で実録と合成の強弱幅の差を求め、絶対値の中央値を取った。単位は dB。本体は20～200 msのレベル、高域は同区間の2 kHz以上の電力割合、初動は0～20 msのレベル。B1 は指令111−12の88組、MAPS はサステインが同じ F−P の20組。初動列のみ高音域76～108の33組と8組。

|案|B1 本体|B1 高域|B1 初動|MAPS 本体|MAPS 高域|MAPS 初動|
|---|---:|---:|---:|---:|---:|---:|
|control・shift|11.144|12.353|5.937|10.637|7.631|10.293|
|edge|11.144|12.238|5.936|10.627|7.665|10.292|
|curve|9.212|12.280|6.164|10.522|7.652|10.412|
|joint|9.210|10.955|6.163|10.513|7.659|10.411|

B1 の本体で curve は1.932 dB、joint は1.934 dB 誤差を縮めた。joint は B1 の高域にも1.398 dB の差がある。ただし、同鍵での絶対誤差の変化を先にとった場合の中央値は −0.207 dB。どの鍵でも均一に大きく改善したという解釈はできない。MAPS の高音域で joint の高域は8鍵中6鍵で悪化。20組から2組を除く全190通りの事後検査では高域の悪化が +0.10 dB を超えた組合せが joint で71通り、curve で0通り。この再標本化を独立の追試には数えない。

B1 高音の初動は curve、joint とも33鍵中27鍵で悪化した。主判定の +0.50 dB の限界内にあっても解決を要する。高音の初動は開始検出への依存があり、特に MAPS には MIDI 時刻より20 ms以上前に音が始まる記録がある。次に固定した複数の観測窓、部分音とそれ以外の成分、音程、減衰を比較する。

## 動作と採否

- 打撃速度の幅81通り、ソフトペダル3位置、88鍵、隣接指令126対、5案で計13,471,920比較。逆転または同速は0。製品の強弱検査は75条件、838,200打を完走。初動と本体の逆転はともに0。全案のうち本体の最小増分は0.0462 dB、鍵間の最大段差は5.7283 dB。既存の検査条件を変更していない。
- 公開 C ABI の480条件、5案で304,800打。ゲート違反なし、最大ピーク0.84548。無踏みの curve では幅60・100・140%でそれぞれ1,304・1,969・2,788打の波形が変わった。ソフトペダルを踏んだ端点試験は shift だけでも全打が変わる。R40c と共通の C++ 30条件・ABI 960条件は一致。
- 970打の対照は既存記録と一致し、ソフトペダルなし、標準幅で指令32以上の769打は全案が同じ。Iowa 44打・Plath 59打も全案で既存の波形から変わらず、この実験に対する識別力はない。
- **curve を次の検査の主案、joint を比較対象とする。** 両案だけが事前の追試条件を満たした。上記の初動の懸念が残るため両案とも本体には取り込まない。意図的な検出点の移動や録音群の追加を行わず、事後診断は主判定と分けて扱う。B2、MAPS の反復用と予備群は未使用。

## 再現と記録の扱い

計画 4e3503f、比較音源 0808108、全件測定 2d2bd16、独立確認 7594ed2。原本は `artifacts/rd07/weak44/full1`、field の接頭辞は `r44b-1`。実録970打に対する測定の JSONL は SHA-256 `a4b6c65714a87e61e22e3a281a80271b984f6199329bd4674330c550abfe1f97`。原録音と個々の特徴はローカルに保管。R37d、R40c の対照原本を照合に使う。新しい実験では出力先と接頭辞の両方を未使用のものにする。末尾の独立確認は full1 の原本専用。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = $env:MKL_NUM_THREADS = '1'
$r = 'artifacts/rd07'
$d = "$r/weak44/new-run"
$tag = 'r44b-new'
$m = 'research.experiments.velocity.weak'
& $py -B -X utf8 -m unittest discover -s research/tests -p weak_response_analysis.py
& $py -B -X utf8 -m "$m.models" "$d/engines" --jobs 2 --parallel 2
& $py -B -X utf8 -m "$m.native" $d --jobs 3
& $py -B -X utf8 -m "$m.abi" $d --workers 3
& $py -B -X utf8 -m "$m.audio" $d "$r/dynamic37/shared-1" --jobs 3
foreach ($n in 'control','shift','edge','curve','joint') {
    & $py -B -X utf8 -m research.study run "$tag-field-dev-$n" field dev "$d/engines/$n" --workers 2 --backend avx2
    if ($LASTEXITCODE) {throw $n}
}
& $py -B -X utf8 -m "$m.report" $d $tag "$r/dynamic40c/full1" "$d/summary.json"
& $py -B -X utf8 research/experiments/velocity/weak_peer/audit.py
~~~

同じ full1 原本から summary.json と second.json を計算し、バイト一致を確認した。集計 SHA-256 は `2334119d6f1ca525798b9e1354e229e45284a853d25522d46bffbef337a13904`。
