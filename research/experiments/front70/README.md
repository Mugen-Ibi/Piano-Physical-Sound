# R70　共通の板の振動を介した局所放射

## F の判断

[比較前の条件](plan.md)・[差分](front.patch)・[単音の集計](../../measurements/front70/tones.json)。**F は棄却。** 第1〜4部分音の初動の変化と、部分音間の左右レベル差の散らばりは両群で実録に近づく。一方でPlathとの初動とモノ化の損失が悪化し、隣接鍵で音の位置が飛んだ。製品は J を保つ。

[測定](measure.py)は各録音の20 Hz高域通過後、左右いずれかがピークの12%に初めて達する時刻を原点とする。平均律での基音を f とし、nf±0.38f のHann窓のパワーを各部分音に割り当てる。初動の動きは左右合算。左右レベル差の散らばりは打鍵ごとの第1〜8部分音の母標準偏差。全体の左右差とモノ化は20〜200 ms。鍵46〜72の対実録平均絶対誤差、dB。J → F。

|録音|打数|初動の動き|左右差の散らばり|0〜20 ms|モノ化損失|850〜1050 ms|
|---|---:|---:|---:|---:|---:|---:|
|Plath 強|18|0.146 → 0.141|2.935 → 2.259|1.221 → 2.298|0.437 → 1.058|2.578 → 2.716|
|BiVib B1 100|27|0.360 → 0.263|2.087 → 1.856|2.028 → 1.208|1.003 → 1.174|2.451 → 2.620|
|同100、予備にない鍵のみ|9|0.403 → 0.304|2.355 → 1.829|2.524 → 1.058|1.472 → 1.594|2.784 → 2.827|
|同67|27|0.365 → 0.244|1.870 → 1.679|1.880 → 1.156|1.027 → 1.258|2.860 → 2.966|
|同34|27|0.326 → 0.216|2.201 → 1.735|2.033 → 1.512|1.121 → 1.174|3.374 → 3.439|

- J の開始に固定した強打でも上の2指標の誤差の縮小は残る。F の発音検出時刻は最大20標本ずれた。B1の速度100・鍵58、速度67・鍵46は[R67](../radiation67/README.md)の左右同一の例。全件を含め、補助の側方比には特に影響が大きい。機種・収音・演奏条件が異なる既知の開発用比較。聴覚の識別閾値に換算しない。
- [MAPS 開発402件と3曲](../../measurements/front70/music.json)。263件で波形が変わり警告の変更なし。和音194件の初動は2.762 → 2.204 dB、包絡3.288 → 3.352、スペクトル5.095 → 5.076、側方比3.827 → 3.983、離鍵150 msが4.440 → 4.589。再打28件の上昇幅7.464 → 7.344。3曲のRMS変化は touch、prism、echo の順に −0.05、−0.27、−0.13 dB。
- [合成比較](music.py)は速度102の5鍵の冒頭1.6秒と3曲の0、11、24秒から各3.2秒。48 kHz、ステレオPCM16、区間のK加重を一致させ、左右共通ゲイン。A→B、順序表を見る前に聴取。実装側では48の丸さとtouch、prismでFをわずかに好み、60でJ、36・66・74・echoは保留。別コンテキストの担当は48・66でJ、prismでF、他は保留。36は出力が同一。どちらも仮説や測定を一部知るAIの参考意見で確信は低い。60の弾いたような響きが消えたとは感じなかった。独立した実録判別や本人の評価を行っていない。
- [検査](check.py)の[1回目](../../measurements/front70/check1.json)・[2回目](../../measurements/front70/check2.json)。44.1、48、96 kHzの各153打で範囲外不変、ペダル再打で64と257標本の分割差0、リセット後無音。48 kHzの離鍵後600〜750 msは111打中最大+2.87 dB。24鍵再打の64標本平均は130.8 → 131.5、132.7 → 132.4 µs。96 kHzの88鍵同時再打で3,840ブロック中期限超過が91 → 78、71 → 65。並行負荷の影響は未分離。実機出力なし。
- CTestのsimdは通過、stereoとstereo_hallは失敗。48 kHz・速度76で74から75へ右対左レベルが −2.647 → +11.622 dBに跳び、隣接上限11.5を超えた。ホールでも12.37の差。[強弱](../../measurements/front70/dynamics.jsonl)は11,176打に逆転なし。ただし速度1と2で鍵57の隣接音量差が6 dBを超え失敗。

## R70b　上の部分音だけに限定した G

**G は比較候補として残す。** F の失敗を見て基音を分離した[追試](plan.md)。判定条件を満たし、隣接鍵での左右の跳びが解消した。Plath の初動と和音の側方比には退行があり、実録らしさや曲での優位を確認できていない。採用版は J のまま。

[単音](../../measurements/front70/G/tones.json)の対実録平均絶対誤差、鍵46〜72、dB。J → G。

|録音|打数|初動の動き|左右差の散らばり|0〜20 ms|モノ化損失|850〜1050 ms|
|---|---:|---:|---:|---:|---:|---:|
|Plath 強|18|0.146 → 0.135|2.935 → 2.254|1.221 → 1.376|0.437 → 0.581|2.578 → 2.619|
|BiVib B1 100|27|0.360 → 0.297|2.087 → 1.808|2.028 → 1.811|1.003 → 0.983|2.451 → 2.518|
|同100、Fの予備にない鍵|9|0.403 → 0.323|2.355 → 1.791|2.524 → 2.031|1.472 → 1.526|2.784 → 2.872|
|同67|27|0.365 → 0.298|1.870 → 1.677|1.880 → 1.479|1.027 → 1.052|2.860 → 2.915|
|同34|27|0.326 → 0.253|2.201 → 1.688|2.033 → 1.942|1.121 → 1.116|3.374 → 3.412|

- 強打で発音原点を J に固定しても主2指標は改善した。発音検出時刻の変化はPlathで最大13標本、B1速度100で18標本、67では67標本。B1の速度100・鍵73〜77では初動の動きの誤差が0.080 → 0.087と逆転し、36〜45では0.379 → 0.349。Plathではそれぞれ0.055 → 0.021、0.754 → 0.716。上表の末端はいずれもやや悪化。Plath の全体の側方比誤差1.763 → 2.172。B1速度100で左右同一の鍵58を事後に除いた26鍵では2.675 → 2.517。
- [開発演奏](../../measurements/front70/G/music.json)は263件で波形が変わり警告の変更なし。和音194件の初動は2.762 → 2.560、包絡3.288 → 3.308、スペクトル5.095 → 5.090、側方比3.827 → 3.902。再打28件の上昇幅7.464 → 7.438。通常単音の側方比は無踏み44件で4.385 → 4.359、踏んだ46件で3.614 → 3.533。3曲の全曲RMS差は touch +0.16、prism −0.03、echo −0.01 dB。ピーク、ファイルのハッシュ、提示順と係数を同表に記録した。
- F と同条件の左右共通ゲイン、独立に並べ直した合成対で、実装側が順序表を見る前に直接比較した。48はGがいくらか丸く感じた一方、60とprismはJをやや好んだ。66、74、touch、echoは保留。36は同一条件なのでこの追試では聴かず。中央ハの弾いた感じは両方で聞こえた。音量を合わせた短い比較で、前の版も聴いたAIの印象。順序は偏っており、順序効果や左右を分離して知覚できたかどうかは不明。
- 主任からの報告では、別の GPT-6.3 Astra は8組を両順で聴いて選好を全て保留。48の鼻に掛かる立ち上がり、60の母音のような音色の固定、66の笛に似た音、74の細い余韻を両方に指摘した。この意見を知った後で主任が B→A と聴くと、48でGが少し丸く感じられる程度。新たな独立票には数えない。
- [検査1](../../measurements/front70/G/check1.json)・[検査2](../../measurements/front70/G/check2.json)。F と同じ各153打が対象外で不変、ペダル再打で分割差0、リセット後無音。離鍵600〜750 msで最大+2.82 dB。24鍵再打の48 kHz・64標本平均134.3 → 133.9、129.1 → 128.6 µs。96 kHzの全鍵同時再打の期限超過84 → 78、76 → 70。CTestの3件、[強弱](../../measurements/front70/G/dynamics.jsonl)の11,176打とも合格。実時間全体の性能は保証しない。

## 何が変わったか

[計算済みの板](../../../engine/acoustics/board.inc)の2入力をそれぞれ中央 M と側方 S に変換。両入力のパワー和から1 Hz刻みで見た150〜2000 Hzのピークを取る。局所的な突出度0.5以上、間隔25 Hz以上とした。ピークごとに2行（入力）2列（M・S）の複素行列 H を作り、実対称行列 Re(HᴴH) の最大固有値の方向を求めた。上付きの H は共役転置。これは計算板の放射の近似で、実物の振動モードを同定した結果ではない。

方向を[計画](plan.md)の結合係数倍した行ベクトル16本を行列 B とする。局所音 u = (M,S) と16振動の速度 v に対し (I+BᵀB) h = u−Bᵀv を解き、2h−u を放射、v を v+2Bh に更新する。回転・減衰前の振動の二乗和増分は ‖u‖²−‖2h−u‖²。回転後に振幅を exp(−1/標本化周波数) 倍する。この部分の理想計算での収支が保たれても、元の分布板などと合流した音圧は変わる。G は基音および別処理の縦振動などを u に入れない。どちらも既存の局所放射の2段の全域通過の前で処理し、弦の運動や受動弦への駆動を変更しない。

[追加観測](probe.py)・[数値](../../measurements/front70/probe.json)。鍵74と75の速度76で、指令後20〜200 msの右対左は J が +3.33、+9.18、F が −2.65、+11.62、G が +3.30、+9.64 dB。F にあった14.27 dBの段差は G で6.35 dBに縮んだ。鍵46〜72・速度102で発音後20〜120 msの部分音ごとに |Im Σ conj(M) S| / (‖M‖ ‖S‖) を求めると、室・分布板なしの第1部分音の中央値は J、F、G の順に0.902、0.817、0.901、第2〜8では0.905、0.822、0.822。J で分布板の有無による差分のパワーは板なしの出力に対し同順の部分音群で −17.38、−11.97 dB。室と板を切っても機構、共鳴、受音処理は含む。

## 再現手順

Windows x64、MSVC 19.52 Release、AVX2、PowerShell 7。[V07](../voicing07/reproduce.md)の環境と開発用のローカル資料だけを使用する。解析用Pythonを `$py`、資料のルートを `$data`、V07の `base/formal/maps/results.json` を `$manifest` に指定。実録は私的研究用。出力は空の専用ツリーで生成する。

~~~powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$env:PYTHONPATH = '.;research/tools'
$m = 'research.experiments.front70'
$dir = 'research/experiments/front70'
git diff --exit-code a890f00 -- engine
foreach ($id in 'J','F','G') {
    if ($id -ne 'J') { git apply "$dir/front.patch" }
    if ($id -eq 'G') { git apply "$dir/upper.patch" }
    try {
        cmake --preset verify -B "build-$id"
        cmake --build "build-$id" --config Release --target atelier_engine atelier dynamics stereo_test simd_test -j 3
    } finally {
        if ($id -eq 'G') { git apply -R "$dir/upper.patch" }
        if ($id -ne 'J') { git apply -R "$dir/front.patch" }
    }
    New-Item -ItemType Directory "artifacts/$id"
    Copy-Item "build-$id/Release/atelier_engine.dll" "artifacts/$id/v.dll"
    foreach ($song in 'touch','prism','echo') {
        & "build-$id/Release/atelier.exe" render "examples/$song.piano" "artifacts/$id/$song.wav"
    }
    if ($id -ne 'J') {
        # F は失敗を記録して G に進む。G の失敗はその場で止める。
        $PSNativeCommandUseErrorActionPreference = $id -eq 'G'
        try {
            ctest --test-dir "build-$id" -C Release -R '^(stereo|stereo_hall|simd)$' --output-on-failure -j 2
            & "build-$id/Release/dynamics.exe" 48000 0 100 > "artifacts/$id/dynamics.jsonl"
        } finally {
            $PSNativeCommandUseErrorActionPreference = $true
        }
    }
}
New-Item -ItemType Directory artifacts/base/formal/maps
Copy-Item $manifest artifacts/base/formal/maps/results.json
& $py -B -m research.experiments.voicing07.transition_maps artifacts J F G --sources $data --workers 2
foreach ($id in 'F','G') {
    & $py -B -m "$m.measure" $id $data > "artifacts/$id/tones.json"
    & $py -B -m "$m.music" $id > "artifacts/$id/music.json"
    foreach ($n in 1,2) { & $py -B -m "$m.check" $id > "artifacts/$id/check$n.json" }
}
& $py -B -m "$m.probe" > artifacts/probe.json
~~~

F の左右2試験と強弱検査は失敗が予想される。G は [front.patch](front.patch)、[upper.patch](upper.patch) の順に適用し、bridge.h と strings.cpp の Git オブジェクト名の先頭が 86fa162、33dc548 となる。処理時間と聴取の判断は再生成した音のハッシュ照合とは分けて扱う。
