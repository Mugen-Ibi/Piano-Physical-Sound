# R66　駒の局所振動と低中音の発音

**試作 S は棄却。** [聞き分けられた5鍵](../listening07/README.md)のうち、上音の周期性に[事前に決めた幅](plan.md)の変化が出たのは1鍵だった。強く打った中音域の平均は実録2群に近づいたが、弱打では遠ざかった。離鍵後も狭い帯域に長く音が残る。J（13fc28b）の製品コードは変更しない。

## 単音で観察した変化

[測定値](../../measurements/onset66/summary.json)は、開発用の鍵27〜76の557打。表は鍵42〜65の強打。左右の1.6〜8.5 kHzを取り出し、発音後2〜40 msで基音の1周期だけ離れた波形の正規化内積を測った。1に近いほど同じ波形が繰り返される。表の周期性はその値の実録との差の絶対値を平均したもの。ほかの3列は3〜48 msの各帯域の強さを40〜120 msの全帯域と比べた値の、実録との平均絶対誤差（dB）。いずれも J → S。

|開発群|打数|周期性|全帯域|1.6〜3.5 kHz|3.5〜8.5 kHz|
|---|---:|---:|---:|---:|---:|
|Plath|16|0.187 → 0.131|0.627 → 0.964|2.269 → 2.459|5.927 → 6.142|
|BiVib B1|48|0.190 → 0.156|1.364 → 1.050|4.417 → 3.496|3.164 → 3.612|
|うち予備観察から外した鍵|16|0.194 → 0.160|1.450 → 1.101|4.898 → 3.870|2.959 → 3.001|
|Iowa|4|0.183 → 0.215|0.197 → 0.326|3.594 → 2.705|11.294 → 11.597|

- Plath の14/16打、B1の36/48打で初期の周期性が近づいた。B1では鍵番号を3で割った余りが1の11/16打でも近づいた。Sの発音位置をJに固定しても主群2つで改善。40〜100 ms では Plath 0.169 → 0.153、B1 0.162 → 0.173。B1の同じ鍵域の中打は2〜40 msで0.122 → 0.098、弱打は0.139 → 0.169。低音27〜41のB1弱打も0.237 → 0.278、66〜76の強打は0.095 → 0.089。
- 速度102の鍵36・48・60・66・74で J と S の初期の周期性の絶対差は0.070、0.007、0.007、0.021、0.007。2鍵で0.04以上が必要だった。鍵36は負の相関が弱まった。平均での改善を、中央ハなどで繰り返しが弱まった証拠には使えない。
- [解析](measure.py)では既存の field.align を使用。20 Hz高域通過後のピークの12%を開始点とし、帯域通過はそこから片方向3次 Butterworth。個別に estimate_partials で基音を求めた。公称音高に戻す例はゼロ。1周期の標本数の小数部は18点の Kaiser 窓付き sinc 補間。左右の積を合算。レベル比較は Hann 窓の二乗和と標本数で補正。周期性には部分音の強弱や非調和性も影響する。録音条件・奏法は異なり、[Plath の型番は未確定](../../../docs/reference-d.md)。B1も含め既知の開発群で、最終評価、B2、予約群は使っていない。

## 駒からの放射と離鍵後の問題

[差分](scatter.patch)は分布板に送る前の力、弦の運動、接触を保つ。分布板に分岐した後、既存の局所応答を経た法線成分 u = (ωq, q′) と局所振動 z に対し、放射に使う座標を a u − b z、次の z を R(b u + a z) とする。a = exp(−λ Δt)、b = √(1−a²)。R は1 kHz基準の1/16オクターブ刻みで部分音に最も近い周波数の回転。理想計算ではこの操作の前後で2組の座標の二乗和は等しい。最終音圧には接線成分、共鳴弦、響板との干渉もある。

- [MAPS開発用402演奏](../../measurements/onset66/music.json)のうち302件で波形が変わった。和音194件の発音誤差は2.762 → 2.693 dB、包絡は3.288 → 3.350、スペクトルは5.095 → 5.115、離鍵150〜250 msは4.440 → 5.067。再打28件の次打前からの上昇幅は7.464 → 7.506。警告付きの演奏も含む。
- [追加の離鍵検査](release.py)・[結果](../../measurements/onset66/release.json)。ペダルなしで165 ms保持した鍵57、速度102の離鍵600〜750 msは −72.77 → −46.64 dBFS。Sの最大ピークは440 Hz付近。速度34と78でも24 dB以上増えた。鍵60の速度102は離鍵150〜250 msで −50.93 → −38.96 dBFS。帯域端で結合を弱めると局所振動の戻りも遅くなる。約440 Hzでは格子の439.06 Hzに近く、λ は下限の約0.721 /秒となり、無入力で60 dB減るのに約9.58秒かかる計算。局所状態はダンパーで減衰せず、発音終了・リセットで消える。実際に9秒間鳴ったことを示す測定ではない。
- [同じ譜面](music.py)で全曲のRMSは《タッチの聴き比べ》+0.17、《光の綾》−0.02、《石段のこだま》−0.05 dB。[比較用ファイルのハッシュ](../../measurements/onset66/pairs.json)。5鍵の初めの1.6秒と順に0・11・24秒からの4秒間を、左右平均、24 kHz、各抜粋の標準偏差を合わせて J、S の順で直接比較した。48では後者の響きがやや丸くなるが、60では両方に鼻に掛かった感じが残った。楽曲でも違和感が減ったとは判断できなかった。順序既知のモデルによる観察。独立した識別試験・人による評価は行っていない。

## 動作と再現

Windows x64、MSVC 19.52、Release、AVX2。[動作検査](check.py)の[1回目](../../measurements/onset66/cost1.json)・[2回目](../../measurements/onset66/cost2.json)。44.1、48、96 kHzで各114打の対象外波形が不変。12鍵ペダル付き反復で64と257標本に分割した差は0、リセット後に無音。[強弱](../../measurements/onset66/dynamics.json)の逆転は48 kHzで11,176打中0。64標本で鍵42〜65を再打する48 kHzの平均処理時間は150.0 → 160.1、148.3 → 163.6 µs。96 kHzの全鍵同時再打は3,840ブロック中に期限超過が92 → 144、98 → 179あった。他の並行作業の影響を除けず実時間の保証はない。

この実験を含む専用の新しい作業ツリーで実行する。PowerShell 7。[V07の環境](../voicing07/reproduce.md)の $py と $data、同実験の base/formal/maps/results.json を指す $manifest を用意する。既に利用できる開発録音がない場合は measure と transition_maps と引数なしの music を省く。MAPS は開発402演奏の識別子とハッシュを照合してから使用する。再ビルドで DLL 自体のハッシュや処理時間は変わりうる。

~~~powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:PYTHONPATH = '.;research/tools'
$patch = 'research/experiments/onset66/scatter.patch'
git diff --exit-code 13fc28b -- engine
cmake --preset verify
foreach ($id in 'J','S') {
    if ($id -eq 'S') { git apply $patch }
    cmake --build --preset verify --target atelier_engine atelier dynamics -j 3
    New-Item -ItemType Directory -Path "artifacts/$id"
    Copy-Item build-verify/Release/atelier_engine.dll "artifacts/$id/v.dll"
    Copy-Item build-verify/Release/atelier.exe "artifacts/$id/"
    foreach ($song in 'touch','prism','echo') {
        & "artifacts/$id/atelier.exe" render "examples/$song.piano" "artifacts/$id/$song.wav"
    }
}
& build-verify/Release/dynamics.exe 48000 0 100 > artifacts/dynamics.json
git apply --reverse $patch
$m = 'research.experiments.onset66'
& $py -B -X utf8 -m "$m.measure" $data artifacts/J/v.dll artifacts/S/v.dll artifacts/measure
& $py -B -X utf8 -m "$m.music" --packets artifacts/pairs > artifacts/pairs.json
New-Item -ItemType Directory -Path artifacts/base/formal/maps
Copy-Item $manifest artifacts/base/formal/maps/results.json
& $py -B -X utf8 -m research.experiments.voicing07.transition_maps artifacts J S --sources $data --workers 2
& $py -B -X utf8 -m "$m.music" > artifacts/music.json
foreach ($run in 1,2) { & $py -B -X utf8 -m "$m.check" > "artifacts/cost$run.json" }
& $py -B -X utf8 -m "$m.release" > artifacts/release.json
~~~
