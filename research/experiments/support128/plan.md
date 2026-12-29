# R128　弦の質量と接触幅で高音の弱打欠損は消えるか

[R103](../strike103/README.md) の L は剛体の衝撃スペクトルの形に近いが、通常打点の連成で弱打の第1モードが落ちた。[R122](../scale122/plan.md) の寸法で弦が重くなれば、接触中の弦の逃げと力の相殺が変わり、欠損が消える可能性がある。一方で旧来のガウス分布は短い弦で支持端を大きく越える。質量と幅を分け、同じ条件で J と L を比べる。

## 固定した5条件

各条件とも打点比・音高・非調和度・減衰・初速・16 kHz のモード上限は既存のまま。J と L は R103 の通常打点のフェルト。以下では左の記号を幾何条件、右をフェルトとし、例えば H/L と書く。

| 条件 | 弦 | 空間分布 | ハンマー |
| --- | --- | --- | --- |
| J | 旧寸法 | σ 8 mm / 旧弦長 | 既定 |
| M | R122 の鋼線径・短弦長・逆算張力 | J と同じ相対幅 | 既定 |
| D | M と同じ | σ 8 mm / 短弦長 | 既定 |
| H | M と同じ | 全幅 6 mm の対称三角分布 | 既定 |
| I | M と同じ | H と同じ | Inria のモデル値 |

[Chabassier ほか、JASA 2013、p.651 式(11)付近](https://perso.ensta.fr/~touze/PDF/Batwoman/chabassier-jasa.pdf#page=4) は積分1の分布を使い、幅は数 mm から約2 cm。H の形と幅は今回の仮定。中心からの距離を y、a = 3 mm として max(1−|y|/a,0)/a を用いる。両端までの距離が a より大きいことを確認し、第 n モードの打点係数を sin(nπp) sinc²(nπa/(2ℓ)) とする。p は打点比、ℓ は弦長、sinc(u) = sin(u)/u。加力と変位の読み取りを同じ係数で行い、両偏極の接触コンプライアンスを再計算する。D のガウス分布は端で切らず既存の式をそのまま比較する。

[Chabassier・Duruflé、Inria RT-0425、§3 式(2)・付録A](https://www.researchgate.net/publication/265569903_Physical_parameters_for_piano_modeling) は i = 1…88。i = MIDI−20 として M_H = 0.0112−6.2348×10⁻⁵ i kg。C5・C6・C7 は 7.96・7.21・6.46 g と表に合う。実測値とは扱わない。I は H から質量と剛性を同じ倍率で変え、各初速で K/M_H と剛体のピーク周波数を維持する。力の絶対量と運動エネルギーは変わる。

## 判定

1. 鍵81〜108、指令1〜127、48・96 kHz の初打。J 条件は従来の [probe](../strike103/coupled.cpp) と両フェルトの14,224打で照合する。第1モード速度の逆転・欠損は J/J でともにゼロ、J/L は順に150・1,375件と155・1,379件が再現条件。指令0の別試験は含めない。
2. F1 は3弦への総力を公称基音で複素積分した絶対値（N s）。打鍵12 ms後の各弦の法線第1モードを uⱼ = ωqⱼ + i q̇ⱼ とする。at_12ms は √(Σ|uⱼ|²/3)（m/s）、bridge は Z |Σuⱼ|（N）、Z = T/(2fℓ)。位相を保った和なのでうなりによる相殺を含む。Z は公称値で全3弦に共通。速度はモード質量にも依存し、同じ速度でも駒への寄与は同じとは限らない。
3. 各量で 20 log₁₀ の振幅比を使う。隣接指令の低下が 0.5 dB 超（各3,528組）、指令20〜80で同じ幾何の J または旧 J/J からの低下が 12 dB 超（各1,708打）なら棄却する。出力の rev/matched/old はこの順。both は両レートで重なる件数。片方のレートだけでも棄却。非有限値、無励振、950 N 到達、12 ms で接触継続または反発速度が (0,初速) の外でも棄却。整合性検査の失敗時は結果を採用しない。
4. 既定実装の力の求根・減衰と三弦の離調を含む。弱打の外挿と微小荷重の数値誤差、寸法推定、接触形状の仮定が残る。駒の指標は第1モードのみの近似。放射用の高域補正は使わず、響板・受動弦・音圧・聴感を評価しない。実演用の音源には入れない。

## 再現

R122 の scale122 作業ツリー直下、MSVC x64 開発用 PowerShell 7.4 以降、NumPy・SciPy。新しい出力先を使う。R122_SCALE は各子プロセスだけに渡す。

~~~powershell
$out = (New-Item -ItemType Directory -Path artifacts/replay128 -ErrorAction Stop).FullName
python -B -X utf8 -m research.experiments.strike103.felt "$out/calibration.tsv" > "$out/wall.txt"
if ($LASTEXITCODE) { throw 'calibration failed' }
cl /nologo /std:c++20 /EHsc /O2 /fp:precise /Iengine /Iengine/include research/experiments/support128/coupled.cpp /Fo"$out/support.obj" /Fe"$out/support.exe"
if ($LASTEXITCODE) { throw 'build failed' }
foreach ($name in 'ref','J','M','D') {
    $trial = if ($name -eq 'ref') { 'J' } else { $name }
    $params = '"{0}/calibration.tsv"' -f $out
    if ($name -eq 'ref') { $params += ' ref' }
    $p = Start-Process -FilePath "$out/support.exe" -ArgumentList $params -WindowStyle Hidden -Wait -PassThru -Environment @{R122_SCALE=$trial} -RedirectStandardOutput "$out/$name.csv" -RedirectStandardError "$out/$name.err"
    if ($p.ExitCode) { throw "failed $name" }
}
python -B -X utf8 -m research.experiments.support128.report "$out"
if ($LASTEXITCODE) { throw 'report failed' }
~~~
