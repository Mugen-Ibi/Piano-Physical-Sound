# R69　ハンマーの表層を芯から分けたときの発音

**試作 I を棄却。** 表層が芯より先に押し戻されると仮定した。BiVib B1 と Iowa の強打では第6・7部分音の強さが実録に近づいた。Plath では離れ、発音後の音色変化は3群とも離れた。中央ハでは同じ変更が2台の実録に対して逆に働いた。製品には J を残す。

[事前計画](plan.md)・[接触モデルの差分](crown.patch)・[測定](measure.py)・[集計](../../measurements/malleus69/summary.json)。過去に利用した開発用録音のみ。鍵31〜76の514打、既定値、48 kHz。楽器、録音環境、速度対応が異なり、実測対象に対する主観的な近さや Model D の再現度は判定できない。

## 誤差を生んだ音

30〜160 ms の H6・7 のパワー和を H1〜4 の和に対する dB で表す。鍵45〜66、各組で実録との平均絶対誤差。V は同じ内部ばねと粘性を持ち、表層の相対運動の慣性だけを外した対照。

|開発群と速度|打数|基準 J|表層の慣性 I|対照 V|
|---|---:|---:|---:|---:|
|Plath 102相当|15|3.479|3.719|3.649|
|B1 100|22|4.985|4.173|4.704|
|上のうち予備観察に使わなかった鍵|7|5.842|4.710|5.386|
|B1 67|22|5.059|3.278|3.798|
|B1 34|22|7.562|4.936|4.618|
|Iowa 116相当|4|2.603|1.952|2.366|

- 鍵36、48、60、66の強打102で比率は J から順に +0.41、−0.59、−3.60、−0.83 dB。1 dB以上変わったのは必要な2鍵のうち1鍵。鍵74は同一。鍵60の Plath は −8.61 dB、J は −10.83、I は −14.43。B1 速度100は −20.17、J は −11.14、I は −14.93。鍵48の Plath は −5.97、B1 は −10.74 だが、I は各々 −2.51、−2.69 dB にとどまった。鍵ごとに必要な変化が違う。
- 発音点は20 Hzの高域通過後、片側でも鍵ごとのピークの12%に達した最初の時点。Hann 窓、左右パワー和。推定基音 f、非調和係数 B により n f √(1+B(n²−1)) の左右 min(0.38f, 2/窓長秒+0.008×中心周波数) Hz を加算。[事後確認](fixed.py)では合成の発音点を J に固定し、公称倍音の左右0.30基音幅に広げた。[結果](../../measurements/malleus69/fixed.json)は Plath 3.480 → 3.720、B1 速度100は4.983 → 4.161。採否は変わらなかった。
- 3〜48 ms の1.6〜3.5 kHz を40〜120 msの全帯域と比較。誤差は Plath 2.29 → 4.26、B1 速度100は3.78 → 2.38、Iowa 強打3.59 → 1.80 dB。[R66](../onset66/README.md) の初期周期性誤差は順に0.174 → 0.161、0.167 → 0.149、0.183 → 0.119。全帯域で同じ窓の強さを比べた誤差は順に0.612 → 0.614、1.448 → 1.481、0.197 → 0.232 dB。
- 30〜160 ms から230〜380、720〜910 ms への音色変化を、各窓で規格化した40 ERB帯域（下限 −55 dB）の差で測った。誤差は順に3.112 → 3.145、4.251 → 4.302、3.504 → 3.604 dB。B1の速度45以下88打では6.293 → 6.606 dB。弱打の30〜160 msの実レベルも J より平均2.33 dB下がった。高域の弱い信号と録音背景は分離していない。
- [直接比較](listen.py)は同じ区間の K 加重パワーを合わせた合成単音。J→I の順を知ったモデルによる聴取。ステレオ48 kHzで鍵48、60、66、モノ24 kHzで36、48、60、74の各速度102と48の34、60の67を比較。鍵48の角は少し取れたが、中央ハは両版とも鼻にかかった立ち上がり。私的に Plath、B1、J、I の順でも48、60、66をモノで比較した。B1の音が広がっていく感触を I からは聴き取れなかった。空間条件も異なる。匿名試験や本人による判断は行っていない。

## 実装と追加検査

内部変形 z は中点則。D=m+hc/2+h²k/4、刻み h、力 F、重み w とすると平均速度は (m v₀−hkz₀/2+hwF/2)/D。次の圧縮量から z の自由予測を引き、接触のコンプライアンスに h²w/(2D) を加算。既存の単独・4鍵の求根を共有した。離脱判定の変位上限に √(z²+m v²/k) を追加。内部モードの無荷重時には中点則でエネルギーが増えない。音源全体の受動性や実物の層構成を証明したものではない。

[検査コード](check.py)・[出力](../../measurements/malleus69/check.json)。Windows x64、MSVC 19.52、Release、AVX2、C API、音声機器は使用せず。

- 鍵31〜69、48 kHzで全127速度。0〜20 ms、20〜200 msの音量逆転は両版ゼロ。後者の最大隣接鍵差5.44 → 5.83 dB。速度1と127の平均差49.72 → 53.08 dB。44.1、48、96 kHzの各153打で対象外の出力は一致。ペダルを踏んだ12鍵の再打はリセット後の再現性を確認。64と257フレームでの差は最大3.64×10⁻¹⁰。
- [Aalto の開発用 Steinway C](../../../docs/dampers.md) の6鍵、速度76相当。離鍵後の誤差は無踏み1.826 → 1.831、部分踏み2.329 → 2.389、全踏み1.646 → 1.717 dB。記録の各行は実録の離鍵時刻を −40、0、+40 ms 動かした順。
- 64フレームで交互順、各3840ブロック。48 kHz・24鍵の同時再打の平均は162 → 156 µs、期限超過はともにゼロ。96 kHz・88鍵では345 → 354 µs、期限超過79 → 94。共有マシンでの単回測定であり、速度の優劣を確定できない。

## 再現

製品が a890f00 と同じ、実験コードを含む使い捨ての作業ツリーで実行する。下の `$root` は開発用実録のあるリポジトリ、`$py` は[研究環境](../../README.md)の Python。録音もバイナリも Git に含めない。

~~~powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$env:OPENBLAS_NUM_THREADS = '1'
$path = 'engine/physics/strings.cpp'
$patch = 'research/experiments/malleus69/crown.patch'
$out = 'artifacts/r69'
New-Item -ItemType Directory $out
git diff --exit-code HEAD -- $path
cmake --preset verify -DATELIER_BUILD_BENCHMARKS=ON
foreach ($id in 'J','I','V') {
    if ($id -eq 'I') { git apply $patch }
    if ($id -eq 'V') {
        (Get-Content -Raw $path).Replace('bool massless = false','bool massless = true') |
            Set-Content -Encoding utf8NoBOM -NoNewline $path
    }
    cmake --build --preset verify --target atelier_engine -j 3
    Copy-Item build-verify/Release/atelier_engine.dll "$out/$id.dll"
}
git restore --source=HEAD --worktree -- $path
$m = 'research.experiments.malleus69'
& $py -B -m "$m.measure" $root $out "$out/data"
& $py -B -m "$m.fixed" $root $out "$out/data"
& $py -B -m "$m.listen" $out "$out/ears"
& $py -B -m "$m.check" $out "$root/build-grand/damp1" "$out/data/check.json"
~~~

集計の3列は J・I・V、4列は実録・J・I・V。wins と change は I・V の順。DLL のハッシュはビルドに依存する。details は録音・合成の各ハッシュと測定行を含むローカル JSON の SHA-256。
