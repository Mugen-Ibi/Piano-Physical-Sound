# R41k の再実行

[事前計画](plan.md)と[補足](roots-plan.md)。リポジトリ直下で PowerShell を使う。必要なものは R41d の win1 と linux1 各 run/3-base.bin、リビジョン 3433956、MSVC x64、既設 Ubuntu のビルド環境、Windows 側の NumPy。下の k2 は未使用名に変える。出力は artifacts/rd07/trace41 配下。ビルドを直列化し、実行ごとに成功を確認する。

~~~powershell
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$p = 'artifacts/research-env/Scripts/python.exe'
$n = 'k2'
function Invoke-Trace41Local($module, $mode) {
    & $p -B -X utf8 -m "research.benchmarks.attack.trace41.$module" $n $mode
    if ($LASTEXITCODE) { throw "$module $mode" }
}
function Invoke-Trace41Linux($mode) {
    wsl.exe -d Ubuntu --exec sh artifacts/architecture/linux-env.sh env CMAKE_GENERATOR=Ninja OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B -X utf8 -m research.benchmarks.attack.trace41.collect $n $mode
    if ($LASTEXITCODE) { throw "Linux $mode" }
}
& $p -B -X utf8 -m unittest research.benchmarks.attack.trace41.test_trace
if ($LASTEXITCODE) { throw 'test' }
foreach ($mode in 'build', 'control') {
    Invoke-Trace41Local collect $mode
    Invoke-Trace41Linux $mode
}
Invoke-Trace41Local study prepare
foreach ($mode in 'self', 'cross') {
    Invoke-Trace41Local collect $mode
    Invoke-Trace41Linux $mode
}
Invoke-Trace41Local study report
& $p -B -X utf8 -m research.benchmarks.attack.trace41.roots $n
if ($LASTEXITCODE) { throw 'roots' }
Invoke-Trace41Local study verify
Invoke-Trace41Local roots --verify
~~~

初回の k1 を検算する場合は変数 n を k1 にして最後の2行だけを実行する。測定済みファイルは上書きしない。各 OS の control/abi.bin は R41d から抽出した 48 kHz 2履歴、control/observed.bin は算術結果の保存用。先頭から SSE2、AVX2 の順。各幅 35199 標本 × 88 鍵 × 56 バイト、鍵は MIDI 21–108 昇順。各行はリトルエンディアンの float32 13個と uint32 1個。最初の7語は Contact 構造体の順で、次に接触力、更新前の xh と vh、混合前の tone、side、drive、末尾はレンダー有無。dt が 0 なら接触計算なし。自環境の力を戻す self と、他環境から転記する cross の donor.bin は各幅に uint32 の鍵番号と float32 の 35199 値。stderr.log に鍵番号と、指定した力と実際の力が異なった標本数を記録する。コピー対象鍵の選択根拠と打別記録は summary-v2.json、参照根の局所比較は roots-v2.json。

### 独立計算

~~~powershell
& $p -B -X utf8 -m research.benchmarks.attack.trace41.recount $n
if ($LASTEXITCODE) { throw 'recount' }
Invoke-Trace41Local recount --verify
~~~

既存 k1 は最後の検算行のみ。NumPy を使わず接触力をキーオフセットから直接読み、閾値の初回通過、最大と二乗和、ステレオの最大差と電力比を math.fsum で再計算する。recount.json が独立集計。

### 追加検査の手順

[初期モード表の転記](seed-plan.md)と[同入力の演算列](math-plan.md)を k1 とは別のビルドで検査する。以下も n は同じ試行名。転記候補は両幅の差がある語を抽出して決めた。ここでは k1 で実測した候補を列挙する。末尾の数は1起点の部分音番号、c と s の次の番号は0起点の弦番号。各環境で受け取った全ワードは出力ファイルと照合する。

~~~powershell
function Invoke-Trace41Both($module, [string[]]$steps) {
    & $p -B -X utf8 -m "research.benchmarks.attack.trace41.$module" $n @steps
    if ($LASTEXITCODE) { throw "win $module" }
    wsl.exe -d Ubuntu --exec sh artifacts/architecture/linux-env.sh env CMAKE_GENERATOR=Ninja OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python3 -B -X utf8 -m "research.benchmarks.attack.trace41.$module" $n @steps
    if ($LASTEXITCODE) { throw "linux $module" }
}
Invoke-Trace41Both seeds @('build','base')
Invoke-Trace41Local seed_analysis prepare
Invoke-Trace41Both seeds @('self','cross','rotation','output')
Invoke-Trace41Local seed_analysis report
& $p -B -X utf8 -m research.benchmarks.attack.trace41.seed_analysis $n prepare --individual
if ($LASTEXITCODE) { throw 'prepare' }
Invoke-Trace41Both seeds @('s2-15','hc-20','s1-22','hs-28','c1-32','hc-32','c0-34','c1-33','baseSide-48','c2-54','c2-61','s1-66')
& $p -B -X utf8 -m research.benchmarks.attack.trace41.seed_analysis $n report --individual
if ($LASTEXITCODE) { throw 'report' }
Invoke-Trace41Both replay_math @('build')
Invoke-Trace41Local replay_math report
~~~

既存 k1 の追加検査はこの3種だけ検算する。

~~~powershell
Invoke-Trace41Local seed_analysis verify
& $p -B -X utf8 -m research.benchmarks.attack.trace41.seed_analysis $n verify --individual
if ($LASTEXITCODE) { throw 'individual' }
Invoke-Trace41Local replay_math verify
~~~
