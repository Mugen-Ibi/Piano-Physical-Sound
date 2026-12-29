# R21　響板に加わる力の位置と向き

**8点の分散荷重と、2点に横力のモーメントを加える方式をともに見送る。** 固定した長駒1点の応答では、同じ計算板の別の位置の左右差を高域で再現しにくい。ただし8点を補間すると特定の鍵で片側に偏り、横力の追加も複数楽器で安定した改善にならなかった。c7eb5db の合成器を維持する。

[測定値・全パッチ](../../research/measurements/rd07/flexplate.json) ／ [解析](../../research/tools/flexplate.py) ／ [解析の試験](../../research/tests/flexplate_analysis.py) ／ [板の仮定](../plate.md) ／ [畳み込み](../acoustics/radiation.md)

## 固定した2入力で失う情報

[弦](../../engine/physics/strings.cpp)が分布響板へ送る能動弦の荷重は、MIDI 35以下で低音駒のみ、51以上で長駒のみとなる。間を平滑に混合する。個々の弦、アクション、共鳴弦、室、局所放射などは別に左右差を作る。以下の制約は**分布響板へ送る能動弦の経路**に限る。

[既存モデル](../../research/soundboard/plate.cu)の駒中心線上でガウス荷重の中心だけを動かし、同じ板をCUDAで再積分した。座標は m、低音駒 B、長駒 T。入力順は各行の左から右。p0の生応答と[係数化](../../research/tools/bake_board.py)後の Q23 は既存のSHA-256と一致した。質量・剛性・損失・格子・観測点は不変、安定性の上限3.39446 < 4。計算は1組ずつ、RTX 5070 Laptop、割り当て約784 MiB、約15–16秒/組。録音や実測応答を係数に使わない。

| 組 | 第1入力の y | 第2入力の y | 用途 |
|---|---|---|---|
| p0 | B 1.35 | T 0.51 | 従来の点 |
| p1 | B 1.71 | T 1.45 | 追加 |
| p2 | B 1.17 | T 1.13 | 追加 |
| p3 | T 0.32 | T 0.82 | 追加 |
| p4 | B 1.53 | T 1.29 | 検算用の中点 |
| p5 | B 1.26 | T 0.975 | 検算用の中点 |
| p6 | T 0.415 | T 0.665 | 検算用の中点 |
| p7 | B 1.35 | T 0.51 | 横力のモーメント |

各周波数の追加点と既存点の左右複素応答を h, g とする。既存点に任意の複素ゲインを掛けたときの残差エネルギー比は Σ(‖h‖² − |gᴴh|²/‖g‖²) / Σ‖h‖²。各周波数で自由に利得と共通位相を選べるので、実装可能なフィルターより有利な下限である。別に、帯域内で一定の符号付き実数2個で既存2点を最小二乗合成した。こちらは2点の混合に周波数依存を許さない。2点の複素ゲインを両方自由にしたときの下限とは異なる。

| Q23、追加した長駒4点の単純平均 | 40–125 Hz | 125–500 | 500–1000 | 1–2 kHz | 2–4 | 4–8 |
|---|---:|---:|---:|---:|---:|---:|
| 長駒1点、複素ゲイン | 5.6% | 19.3% | 39.9% | 39.1% | 46.5% | 45.8% |
| 2点、実数係数 | 25.7% | 79.1% | 96.3% | 92.4% | 94.0% | 96.1% |

この差は板の計算内部での位置依存性を示す。実物の高域モードや各鍵の荷重点は同定できていない。特に高域では10 mm格子の分散誤差、補強材の形状、点ごとの正規化に注意が要る。

## 仮説A　駒の位置で能動弦を振り分ける

低音駒の y は 1.71 − 0.54 clip((鍵−21)/29)、長駒は 1.45 − 1.13 clip((鍵−36)/72)。clip は0〜1。駒間の既存の分担は維持し、各駒で y が隣り合う2点へ線形に分けた。低音の8段の全域通過を追加経路にも適用。共鳴とアクションは従来点に残し、出力を室の手前で合成した。

検算用の6中点を独立に積分し、隣接点の半和と比べた。高域で隣接点が同相でなければ、半和はエネルギーを失う。実際に1–2、2–4、4–8 kHzの帯域レベルの平均符号付き誤差は −3.03、−3.90、−3.10 dB。重みの二乗和を1にする等電力補間では −0.02、−0.89、−0.09 dBになった。一方、複素応答の二乗誤差を中点のエネルギーで割った値は2–4 kHzで1.75→2.30へ悪化した。共通ゲインを調整しても左右の位相差は直らない。

- full は線形補間、half はその変化量を半分にする。high は移動させる分だけを1 kHzの一次高域通過に通す。係数 α = 1 − exp(−2π1000/fs) の一次平滑値を元信号から引く。低域は既存点へ戻す。
- power は各駒で線形重みをその2ノルムで割る。中点の検算から追加した。低域の同相成分も増幅するため、全帯域で荷重を保存する方式ではない。

## 仮説B　駒を傾ける横力を独立させる

弦の横偏極を表す h と既存の hPickup・bridgeRatio の積の和に、分離した第2の横成分を加えて荷重 Q とした。縦力の入力にまとめていた横成分を別の空間応答に送る。各駒の元の単位力積の分布を G とし、高さ25 mmでの横力を 0.025 ∂G/∂x の鉛直分布で近似した。ガウスの中心 x₀、標準偏差 σₓ に対し −0.025(x−x₀)G/σₓ² である。連続無限平面で積分は0、xの一次モーメントは −0.025 m。高さは仮定値。実際の駒のねじり変形、接触面積の変化は解かない。

p7は微分前の G の積分で荷重を正規化する。保存時の二乗和正規化を一度戻し、p0と共通のゲイン、共通の最小位相補正を使った。Q23 の先頭タップは全経路0。全エネルギーの0.1%に達するのは45、27標本。4–8 kHzの単位横力の応答は同じ点の単位縦力比で +2.99、+3.83 dB、40–125 Hz は −24.61、−20.34 dB。横力と縦力を実際に同じ大きさで励振するわけではない。

元の荷重を F、元の応答を H、微分荷重の応答を D として H(F−rQ) + sDQ を計算した。plus と minus は r=0、replace と invert は r=1。符号 s は順に +1, −1, +1, −1。横偏極の既存係数には板に対する向きの測定値がないため両向きを調べた。r=0は同じ横成分を二重に投影する近似、r=1はその鉛直寄与を全て除去する極端な仮定。局所音の混合は変えない。全案とも遅延、フィルター、畳み込みは現在および過去の入力のみを使う。板から弦への帰還は増やさない。

## 開発群での結果

[固定した開発群](plan.md)の Plath 59鍵と Iowa 44打鍵。[field_study](../../research/tools/field_study.py)の4窓（20–200、220–400、400–600、850–1050 ms）で、実録音の各窓の総パワー比が −30 dB 以上の帯域だけを使う。幅は 10 log₁₀(0.5 − Re C/(L+R))、モノは符号をプラスに変える。L, R は左右パワー、C は左と右の複素共役との積の和。左右差は |10 log₁₀(R/L)|。1–8 kHzは1、2、4、8 kHzを境界にして打鍵内、楽器内の順に平均。対象は59、40打鍵。平均ERBは0–20 msも含む5窓の既存指標。表の単位は dB、各欄は Plath / Iowa のMAE。最大偏りは[既存試験](../../tests/stereo.cpp)の通常設定、3レート×3強度×88鍵。

| 試作 | 全帯域幅 | 1–8 kHz 幅 | 平均ERB | 最大偏り |
|---|---:|---:|---:|---:|
| stock | 3.051 / 5.733 | 2.086 / 2.296 | 4.669 / 5.913 | 9.79 |
| bypass（板0%） | 3.009 / 5.770 | 2.131 / 2.437 | 4.788 / 5.746 | — |
| full | 2.990 / 5.618 | 2.091 / 2.326 | 4.735 / 5.915 | 12.52 |
| half | 3.043 / 5.694 | 2.137 / 2.357 | 4.704 / 5.855 | 11.05 |
| high | 3.021 / 5.790 | 2.067 / 2.378 | 4.727 / 5.887 | 10.85 |
| power | 2.994 / 5.564 | 2.093 / 2.270 | 4.726 / 5.976 | 12.68 |
| plus | 3.079 / 5.722 | 2.140 / 2.271 | 4.663 / 5.949 | 9.52 |
| minus | 3.021 / 5.744 | 2.026 / 2.314 | 4.669 / 6.005 | 10.01 |
| replace | 3.041 / 5.756 | 2.073 / 2.336 | 4.659 / 5.928 | 9.68 |
| invert | 2.985 / 5.776 | 1.962 / 2.385 | 4.694 / 5.981 | 10.34 |

Aの全案で上限10.5 dBを超えた。power は隣接鍵の差も11.66 dBで上限11.5 dBを超える。full の全帯域改善は主に1 kHz未満（3.781→3.691、7.132→6.946）。0–20 ms の1–8 kHz幅は2.426→2.646、2.939→3.273へ悪化した。

Bでは1–8 kHzの絶対左右差と全帯域のうなり誤差が両楽器とも下がった minus を追加検査した。左右差は3.081→3.032、3.598→3.529 dB。ただし改善は26/59、19/40打鍵。[鍵単位の再標本化](../../research/tools/field_compare.py)4096回の変化の95%記述区間は −0.147〜+0.043、−0.199〜+0.050 dB。Iowaで同帯域のモノ化誤差は2.340→2.424 dB。開発中の選択が入るので独立の検定には使えない。

### minus の多声と実装

[MAPS](maps.md) ENSTDkCl dev 402件。同期等に注意のある6、1、8、0件をそれぞれ含む。除外後も測定ファイルに記載。両版で全MIDIと各開発録音のSHA-256を照合した。

| 条件 | スペクトル | 包絡 | 側方成分 |
|---|---:|---:|---:|
| 保持90件 | 6.710→6.760 | 4.112→4.109 | 3.987→3.965 |
| 連打28件 | 5.896→5.895 | 3.759→3.760 | 3.398→3.424 |
| 短音90件 | 6.668→6.691 | 3.484→3.514 | 5.424→5.417 |
| 和音194件 | 5.092→5.081 | 3.261→3.266 | 3.828→3.849 |

[PCD R4](../acoustics/ensemble.md) 既知5区間のスペクトル距離は7.198→7.192 dB、包絡5.059→5.060、側方成分0.945→0.951、高域3.307→3.408。異なる条件で空間と音色の両方を改善する結果が得られず、開発段階で打ち切った。field check、MAPS check・reserve の録音、PCD holdout、BiVib、実測IRには進んでいない。

- minus は関連CTest 10件に合格。既存の simd にモーメント2経路を加えた別試験も44.1、48、96 kHzで合格し、駒入力群の最悪残差は −117.08 dB。通常設定で最大隣接差10.24 dB、最小モノ比 −6.89 dB、レート間の最大偏り変化0.304 dB。全127強度の走査、実機演奏、外部リスナーによる判定は実施していない。
- 分散量・モーメントをそれぞれゼロにした対照で、MIDI 21, 35, 38, 41, 57, 86, 108 の速度102の合成 WAV は全て stock とバイト一致。
- [負荷測定器](../../research/benchmarks/performance.cpp)で予熱1組後、順を交代する6組のスレッドサイクル比の中央値は、48 kHz・128標本で単音1.186、12鍵再打鍵1.109、ペダルあり88鍵1.039、96 kHz・64標本の12鍵再打鍵1.100。処理中の計測対象の動的確保は0件。各組内で同一条件の出力ハッシュが一致し、非有限値や絶対値0.991超過なし。オフラインでブロック時間を超えた回数は順に0→0、3→0、0→1、0→1。別作業の並行実行があり、機器でのドロップアウト率を推定できない。

次に入力位置を増やす場合は、解いた中点を使って放射の位相と帯域エネルギーをともに検査する。強い位相変化を伴う位置では単純な圧力補間だけでなく、必要な空間刻みや各位置の伝搬遅延そのものが課題に残る。

## 再現方法

Windows PowerShell 7、x64 MSVC、CUDA と [板の生成環境](../plate.md)、既存の解析用 Python 環境を使用。パッチは全て c7eb5db からの差分。測定値の patches をUTF-8のLFで保存し、別の展開先に適用して、試験時のソースとバイト一致を検査した。生成可能な整数係数は含めずハッシュを保存。以下はプロジェクト直下から新規フォルダーを使う。

~~~powershell
$ErrorActionPreference = 'Stop'
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$d = 'build-r21-replay'
New-Item -ItemType Directory $d | Out-Null
git archive --format=tar --output="$d/base.tar" c7eb5db
$j = Get-Content -Raw -Encoding utf8 research/measurements/rd07/flexplate.json | ConvertFrom-Json
foreach ($p in $j.patches.psobject.Properties) {
    [IO.File]::WriteAllText("$PWD/$d/$($p.Name).patch", $p.Value)
}
foreach ($p in $j.scripts.psobject.Properties) {
    [IO.File]::WriteAllText("$PWD/$d/$($p.Name)", $p.Value)
}
foreach ($t in 'plate','base','sim','normalized','yaw') {
    New-Item -ItemType Directory "$d/tree-$t" | Out-Null
    tar -xf "$d/base.tar" -C "$d/tree-$t"
}
git -c core.autocrlf=false apply --directory="$d/tree-plate" "$d/solver.patch"
Push-Location "$d/tree-plate"
./tools/build_plate.ps1
./build-plate/plate.exe --out p0.bin > center.log
foreach ($i in 1..7) {
    ./build-plate/plate.exe --pair $i --out p$i.bin > p$i.log
}
foreach ($i in 0..6) { python research/tools/bake_board.py p$i.bin src/p$i.inc }
python research/tools/bake_moment.py p0.bin src/moment.inc
Pop-Location
foreach ($t in 'base','sim','normalized','yaw') {
    $tree = "$d/tree-$t"
    if ($t -ne 'base') {
        $patch = @{sim='distributed'; normalized='power-model'; yaw='rocking'}[$t]
        git -c core.autocrlf=false apply --directory="$tree" "$d/$patch.patch"
        Copy-Item "$d/tree-plate/src/p?.inc","$d/tree-plate/src/moment.inc" "$tree/src"
    }
    cmake -S $tree -B "$d/$t"
    cmake --build "$d/$t" --config Release --target atelier stereo_test --parallel 2
}
~~~

測定ファイルの design は試作名ごとのビルド名と設定。環境変数 FLEX_HZ、FLEX_DEPTH、FLEX_BASS、FLEX_GAIN、FLEX_SIGN、FLEX_REMOVE は試験用CLIだけが参照する。新しいシェルでこれらが未設定の状態から実行する。既知の開発録音と注釈はローカルに必要。

~~~powershell
$paths = @()
foreach ($p in $j.design.psobject.Properties) {
    $name = $p.Name
    $exe = "$d/$($p.Value[0])/Release"
    $options = @()
    $vars = @()
    foreach ($v in $p.Value[1].psobject.Properties) {
        if ($v.Name -eq '--plate') { $options += @('--plate','0') }
        else {
            $vars += $v.Name
            Set-Item "Env:$($v.Name)" ([string]$v.Value)
        }
    }
    python research/tools/field_study.py "$exe/atelier.exe" dev "$d/$name" --workers 2 @options
    if ($name -ne 'bypass') { & "$exe/stereo_test.exe" > "$d/$name/stereo.jsonl" }
    foreach ($v in $vars) { Remove-Item "Env:$v" }
    $paths += "$d/$name"
}
python research/tests/flexplate_analysis.py
python research/tools/flexplate.py --board "$d/tree-plate" --field @paths --out "$d/joint.json"
$stock = "$d/base/Release/atelier.exe"
$minus = "$d/yaw/Release/atelier.exe"
python research/tools/maps_study.py $stock dev "$d/maps-stock" --workers 2
$env:FLEX_SIGN = '-1'
python research/tools/maps_study.py $minus dev "$d/maps-minus" --workers 2
python research/tools/ensemble.py $stock $minus --split dev --out "$d/pcd-minus.json"
cmake --build "$d/yaw" --config Release --target model_test radiation_test coupling_test hammer_test sustain_test expression_test simd_test perf --parallel 2
ctest --test-dir "$d/yaw" -C Release -R '^(model|radiation|coupling|hammer|sustain|stereo|stereo_hall|expression|simd|cli)$' -j 1
git -c core.autocrlf=false apply --directory="$d/tree-yaw" "$d/torque-test.patch"
cmake --build "$d/yaw" --config Release --target simd_test --parallel 2
& "$d/yaw/Release/simd_test.exe"
Remove-Item Env:FLEX_SIGN
cmake -S "$d/tree-base" -B "$d/bench"
cmake --build "$d/bench" --config Release --target perf --parallel 2
Push-Location $d
python controls.py
python bench.py
Pop-Location
~~~

試作時は同じ展開先のソースを切り替えて別のビルド先に生成した。負荷計測用の基準を最初にビルドした際に、切替後のソースも再コンパイルされたため、その perf は使わず、別途展開した無変更のソースから bench を再ビルドした。基準CLIは最初のハッシュと一致。上記の再現手順では最初から各ツリーを分離している。stereo_test は仮説Aの4条件で非ゼロ終了する。
