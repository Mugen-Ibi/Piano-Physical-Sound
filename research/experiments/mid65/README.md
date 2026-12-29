# R65　中音域で複弦が一緒に動くときの駒の負荷

**試作 M は棄却。** [事前計画](plan.md)で課した第1部分音と上の部分音の相対変化が、強打で実録3群とも遠ざかった。音の引きを早める箇所はあるが、中央ハの一本調子な響きが解消したとは判断できない。製品は J（101edb3）のまま。

## どこで差が出たか

鍵45〜71、強打（速度91以上）。[測定値](../../measurements/mid65/results.json)は J → M の順。実録との差の絶対値を部分音、時刻、録音について平均した dB。H1〜3の変化はそれぞれの初期値が基準。相対変化は H2〜8 から H1 の変化量を引く。末端は全帯域の最終窓と初期窓のレベル差。

|開発用録音|打数|H1〜3の変化|H1に対するH2〜8の相対変化|末端|
|---|---:|---:|---:|---:|
|Plath|18|3.484 → 3.850|5.305 → 5.402|2.798 → 2.926|
|Iowa|5|3.725 → 3.697|6.652 → 6.750|2.140 → 2.214|
|BiVib Yamaha DC3 M4 B1|54|4.444 → 4.244|7.181 → 7.257|2.619 → 2.986|

- 速度102、0.8秒でのH1の初期対比は鍵48で −10.91 → −13.73、60で −12.48 → −14.51、66で −14.96 → −15.30 dB。1 dBの変化を2鍵で超えた。しかし鍵60の末端ではレベル低下が21.51 → 20.51 dBにとどまり、逆に残った。H1〜3がそれまでの最小値から回復する最大幅の誤差はPlathで1.418 → 1.363、B1で3.570 → 3.692 dB。初期H1ピーク位置の誤差はPlathで7.57 → 7.30、B1で2.60 → 2.68 cent。
- 弱打（速度45以下）と中打（46〜90）はB1各108打、Iowa各5打。B1のH1〜3変化の誤差は弱打4.46 → 4.28、中打4.33 → 4.14 dB。一方末端は弱打3.09 → 3.52、中打2.88 → 3.33 dB。Iowa弱打ではH1〜3も4.77 → 4.86 dBに悪化。
- [MAPS 開発用402演奏と収録曲](../../measurements/mid65/music.json)。228演奏で合成波形のハッシュが変化。和音194件の包絡誤差は3.288 → 3.114、スペクトルは5.095 → 5.079、初動は2.762 → 2.831 dB。再打28件の立ち上がりは7.464 → 7.485 dB。フラグ付きも含む全件。譜面を変えず先頭から再生成した3曲とも標本数は一致、ピークは0.406未満。全曲のRMSは《タッチの聴き比べ》で0.82、《光の綾》で0.29、《石段のこだま》で0.12 dB下がった。
- [比較音源](pairs.py)は合成だけ。先に J、次に M、各抜粋のモノラルRMSを合わせて24 kHzで比較した。鍵48、60、66は冒頭1.8秒、《タッチの聴き比べ》は冒頭4秒、《光の綾》は11〜15秒、《石段のこだま》は24〜28秒。鍵48、60ではMの引きが少し早いが、中央ハの鼻にかかった響きが両方に残る。曲では内声に厚みが出たと判断できるほどの差を感じなかった。順序既知でのモデルによる直接比較で、人による判定や識別試験は行っていない。

## 実装と検査

[差分](load.patch)では速度と規格化変位を v + i x と表す。弦ごとの回転後の平均だけを、既存の共通損失に加えて exp(−dt × drag × (1 − i f/440)) 倍する。差動成分は変えない。drag は非負であり、追加操作だけでは二乗ノルムが増えない。周波数ごとに評価する近似で、実機の負荷を同定していない。H1の早い段階の減り方だけで帯域全体の消長や余韻の手触りを予測するのは難しい。

[分析](measure.py)は既存の field.align で頭を合わせ、40〜120 msから1420〜1500 msまで20 ms刻みで80 ms Hann窓を取る。平均律の整数倍 ± 基音の38%の範囲の左右合計電力を追う。H1ピークは40〜360 msの Hann窓、±5%内で0.25 Hz刻みの最大値。近接成分や部屋の音を含みうる。打鍵速度の対応も近似。同じ楽器や鍵を繰り返し含む開発比較で、独立評価への一般化はしない。B2、予約群、検証用、外部録音は不使用。

[検査1](../../measurements/mid65/cost.json)・[検査2](../../measurements/mid65/cost2.json)は Windows、MSVC Release、AVX2。44.1、48、96 kHz各183打で対象外の波形が一致。ペダル付き12鍵の再打で64と257標本の分割差は0、リセット後は無音。[48 kHzの強弱](../../measurements/mid65/dynamics.json)は11,176打、逆転0。48 kHzで鍵46〜69を64標本単位で再打した平均処理時間は137.0 → 140.2、129.6 → 133.2 µs。96 kHzで88鍵同時再打では3,840ブロック中、期限超過が91 → 123、71 → 67。並行作業の影響を除けず、実機での出音や締切の保証はない。

## 再現

この実験を含む専用の新しい作業ツリーで、engine が101edb3と一致することを確認する。PowerShell 7 用。Python環境と実録は[V07の手順](../voicing07/reproduce.md)に従い、既存の開発資料だけを参照する。$data はそのルート、$py は解析用 Python、$manifest は同じ V07 の base/formal/maps/results.json。MAPSは事前に固定した402件のダイジェストを照合してから開く。未所持なら実録を伴う比較は省略する。

~~~powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$env:PYTHONPATH = '.;research/tools'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$patch = 'research/experiments/mid65/load.patch'
git diff --exit-code 101edb3 -- engine
cmake --preset verify
foreach ($id in 'J','M') {
    if ($id -eq 'M') { git apply $patch }
    cmake --build --preset verify --target atelier_engine atelier dynamics -j 2
    New-Item -ItemType Directory -Path "artifacts/$id"
    foreach ($file in 'atelier.exe','atelier_engine.dll') {
        Copy-Item "build-verify/Release/$file" "artifacts/$id"
    }
    Copy-Item "artifacts/$id/atelier_engine.dll" "artifacts/$id/v.dll"
    foreach ($song in 'touch','echo','prism') {
        & "artifacts/$id/atelier.exe" render "examples/$song.piano" "artifacts/$id/$song.wav"
    }
}
& build-verify/Release/dynamics.exe 48000 0 100
git apply --reverse $patch
$mod = 'research.experiments.mid65'
foreach ($run in 1,2) { & $py -B -m "$mod.check" > "artifacts/cost$run.json" }
& $py -B -m "$mod.measure" artifacts/J/atelier_engine.dll artifacts/M/atelier_engine.dll --sources $data --out artifacts > artifacts/results.json
& $py -B -m "$mod.pairs"
New-Item -ItemType Directory -Path artifacts/base/formal/maps
Copy-Item $manifest artifacts/base/formal/maps/results.json
& $py -B -m research.experiments.voicing07.transition_maps artifacts J M --sources $data --workers 2
& $py -B -m "$mod.music" > artifacts/music.json
~~~
