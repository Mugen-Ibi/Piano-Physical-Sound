# R67　局所放射の左右に異なる伝搬時間を与える

**試作 D を棄却。** 鍵45〜75では、強打の直後に上音が左右で似すぎる傾向が強まった。低音では改善したが、Yamaha では左右を同じ時間だけ遅らせた対照 C がさらに近い。製品には J を残す。

[事前計画](plan.md)・[試作差分](rays.patch)・[測定](measure.py)・[単音結果](../../measurements/radiation67/tones.json)。D は局所放射の遠い受音点だけ、C はその半分の時間を両側に加える。板の駒中心線と19 cm間隔の受音点を使った左右の相対遅延は鍵36で右に約112 µs、48で右に37 µs、60で左に28 µs。耳介や頭部の回折は含まない。整数部に一次全域通過を加え、低周波で所定の群遅延になるようにした。高域では理想遅延からずれる。受音点手前で他の経路と合流するため、局所経路だけが全域通過でも合成音のスペクトルは変わる。

## 単音

発音後20〜100 ms、2〜4 kHzの左右の複素コヒーレンスの大きさと実録との差。1窓内の帯域和で |Σ L R*| / √(Σ |L|² Σ |R|²) を求めた。各打鍵の絶対誤差の平均。0が実録と一致。D は両群で J から0.02以上下げ、C より小さいことを求めた。

|既知の開発録音、鍵24〜75|有効打数|J|C|D|D が J より改善|
|---|---:|---:|---:|---:|---:|
|Plath 強、速度102相当|35|0.2912|0.2896|0.2945|15|
|BiVib B1 速度100|52|0.2509|0.2243|0.2608|20|
|B1 速度67|49|0.2611|0.2492|0.2487|22|
|B1 速度34|4|0.1481|0.1530|0.1538|1|

- 強打で発音を J の時刻に固定した D も順に0.2944、0.2608。300〜480 msの誤差も0.272 → 0.292、0.295 → 0.329。20〜100 msの鍵24〜44だけなら0.246 → 0.232、0.226 → 0.200、鍵45〜75は0.321 → 0.336、0.268 → 0.302。弱打は実録の当該帯域が −35 dB 以上の4打に限られ、比較材料が乏しい。
- 同窓で250 Hz〜8 kHzをオクターブに分け、有効帯域で左右差と和の各パワー比の誤差を打鍵内で平均。強打のモノ化の損失誤差は1.274 → 1.455、1.583 → 1.717 dBに拡大。40帯域のERB誤差は3.130 → 3.089、3.491 → 3.512 dB。全帯域の0〜20 msと850〜1050 msの相対レベル誤差の変化はどちらの楽器も0.03 dB未満。
- [以前にも確認された左右同一の録音](../velocity/loss45/pole-plan.md)が今回の B1 に2件ある。鍵58・速度100と鍵46・速度67で全長一致。左右差ゼロを −150 dB に切り上げたため、速度100の幅の平均誤差は J 5.753、D 5.750 dBと大きい。事後に該当1件を外すと3.092、3.074 dB。主指標も J 0.2494、C 0.2224、D 0.2604で棄却は変わらない。速度67の該当鍵は元から主指標の帯域条件外。元の全件集計を維持した。
- 鍵ごとの単一の距離差は孤立した周波数成分の左右位相を回す。帯域内の多数の成分がばらばらの方向から届く効果をこの1経路だけで再現できるとは限らない。実録の設置、機種、空間の差も大きい。B2 や留保群を使った最終評価ではない。

## ペダル・曲・負荷

[集計と抜粋](music.py)・[結果](../../measurements/radiation67/music.json)。既知の MAPS 開発402件中325件で出力が変わり、警告の変更なし。通常単音の側方比誤差は無踏み44件で4.385 → 4.443、踏んだ46件で3.614 → 3.742 dB。和音194件では3.827 → 3.803 dB、初動の誤差は2.762 → 2.774 dB。連打28件の立ち上がりは7.464 → 7.447 dB。

- 3曲とも譜面を変えず先頭から再生成し、長さは一致、全曲のRMS差は0.016 dB未満。200 ms単位で J の最大区間から35 dB以内に限ると、モノ化の損失が最も増えたのは《タッチの聴き比べ》の10.8秒で +0.476 dB。
- 合成のみを J、D の順に48 kHzステレオPCM16で直接比較。単音は36・48・60・66・74の速度102で冒頭1.6秒。曲は touch、prism、echo の0、11、24秒から各3.2秒。区間の K 加重レベルを揃え、左右共通のゲインを使用。鍵74の打撃が少し丸く聞こえたが、鍵48・60では鼻に掛かる響きが両方に残り、曲中にも明確な改善を感じなかった。順序既知のモデルによる印象。左右の分離を知覚できた保証や人の評価はない。
- D の stereo、stereo_hall、simd の CTest は3/3。[48 kHzの11,176打](../../measurements/radiation67/dynamics.json)で逆転なし。[検査](check.py)の[1回目](../../measurements/radiation67/cost.json)と[2回目](../../measurements/radiation67/cost2.json)は Windows、MSVC 19.52、AVX2。44.1、48、96 kHz の各87打で鍵80以上が J と一致。ペダル付き12鍵の再打で64と257標本の分割差は最大4.66×10⁻¹⁰、リセット後は無音。48 kHz、24鍵の再打の64標本あたり平均は133.6 → 139.8、129.1 → 134.3 µs。96 kHz、全88鍵の同時再打では3,840ブロック中の期限超過が101 → 129、94 → 105。並行作業を含む端末での観測で、実機出力の試験はしていない。

## 追試

専用の新しい作業ツリーで PowerShell 7 を使用。[V07](../voicing07/reproduce.md)と同じ解析用 Python を `$py`、既存の開発資料のルートを `$data`、V07 の base/formal/maps/results.json を `$manifest` に指定。実録はローカルの研究に限る。再生成時は測定表の数値と音のハッシュを比較する。

~~~powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$env:PYTHONPATH = '.;research/tools'
$p = 'research/experiments/radiation67/rays.patch'
git diff --exit-code 13fc28b -- engine
cmake --preset verify -B build-J
cmake --build build-J --config Release --target atelier_engine atelier -j 3
git apply $p
try {
    cmake --preset verify -B build-D
    cmake --build build-D --config Release --target atelier_engine stereo_test dynamics simd_test atelier -j 3
    cmake --preset verify -B build-C -DCMAKE_CXX_FLAGS=/DATELIER_R67_COMMON
    cmake --build build-C --config Release --target atelier_engine -j 3
} finally {
    git apply --reverse $p
}
New-Item -ItemType Directory artifacts/base/formal/maps
Copy-Item $manifest artifacts/base/formal/maps/results.json
foreach ($id in 'J','D') {
    New-Item -ItemType Directory "artifacts/$id"
    Copy-Item "build-$id/Release/atelier_engine.dll" "artifacts/$id/v.dll"
    foreach ($song in 'touch','prism','echo') {
        & "build-$id/Release/atelier.exe" render "examples/$song.piano" "artifacts/$id/$song.wav"
    }
}
ctest --test-dir build-D -C Release -R '^(stereo|stereo_hall|simd)$' --output-on-failure -j 2
& build-D/Release/dynamics.exe 48000 0 100 > artifacts/dynamics.json
$m = 'research.experiments.radiation67'
& $py -B -m "$m.measure" $data artifacts/tones.json
& $py -B -m research.experiments.voicing07.transition_maps artifacts J D --sources $data --workers 2
& $py -B -m "$m.music" > artifacts/music.json
foreach ($run in 1,2) { & $py -B -m "$m.check" > "artifacts/check$run.json" }
~~~
