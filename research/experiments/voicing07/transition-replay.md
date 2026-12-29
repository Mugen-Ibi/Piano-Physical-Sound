# V07 追加試作の追試

[比較結果](transition.md)・[事前計画](transition-plan.md)。[H の追試](reproduce.md)と同じ Windows、MSVC、Python、AVX2 で実施。コマンドは PowerShell 7、リポジトリのルートから。新しい実行先 `$r` と記録先は空の場所に用意する。利用権のあるローカル開発用録音と、前回の `base` 作業フォルダーを用いる。後者には `v.dll`、`atelier.exe`、`steps.wav` と、比較親3516f18で測定した `formal` の3組が必要。実験の成果物、録音を配布しない。

## 音源

I と J の差分はどちらも H から直接適用する。`projection` は UTF-8、LF 換算の SHA-256。下の例は各作業ツリーを分ける。今回の実験では H をビルド後、同じ作業ツリーを用いて1候補ずつビルドした。最終段階で差分を戻して I をもう一度ビルドし、比較用の演奏の WAV が一致することを確認した。

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$r = 'artifacts/replay-ij'
$data = (Get-Location).Path
$py = (Resolve-Path artifacts/research-env/Scripts/python.exe).Path
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:PYTHONPATH = '.;research/tools'
$mod = 'research.experiments.voicing07'
New-Item -ItemType Directory -Path $r | Out-Null
Copy-Item -Recurse artifacts/repeat/base "$r/base"
$records = Get-Content research/measurements/voicing07/transition/models.jsonl |
    ForEach-Object { ConvertFrom-Json $_ }
foreach ($id in 'boardH','boardI','boardJ') {
    $src = "$r/trees/$id"
    $dst = "$r/$id"
    git worktree add --detach $src 0513a17
    New-Item -ItemType Directory -Path $dst | Out-Null
    if ($id -ne 'boardH') {
        $row = $records | Where-Object id -eq $id
        $patch = Join-Path (Resolve-Path $dst) candidate.patch
        [IO.File]::WriteAllText($patch, $row.patch, [Text.UTF8Encoding]::new($false))
        git -C $src apply $patch
        Copy-Item "$src/engine/parameters/projection.h" "$dst/projection.h"
    }
    Push-Location $src
    try {
        cmake --preset verify
        cmake --build --preset verify -j 3
        ctest --preset verify -j 2 -E 'repertoire|cli|dynamics'
    } finally {
        Pop-Location
    }
    Copy-Item "$src/build-verify/Release/atelier_engine.dll" "$dst/v.dll"
    Copy-Item "$src/build-verify/Release/atelier.exe" "$dst/atelier.exe"
    Copy-Item "$src/build-verify/Release/dynamics.exe" "$dst/dynamics.exe"
    & "$dst/atelier.exe" render examples/steps.piano "$dst/steps.wav"
    if ($id -eq 'boardH') { continue }
    $cases = @(@(44100,0,100),@(48000,0,100),@(96000,0,100),@(48000,0,60),
               @(48000,0,140),@(48000,64,100),@(48000,127,100))
    foreach ($case in $cases) {
        $name = $case -join '-'
        & "$dst/dynamics.exe" @case | Set-Content -Encoding utf8NoBOM "$dst/check-$name.jsonl"
    }
}
```

## 解析

```powershell
$dirs = 'base','boardH','boardI','boardJ' | ForEach-Object { "$r/$_" }
$dlls = $dirs | ForEach-Object { "$_/v.dll" }
foreach ($id in 'boardH','boardI','boardJ') {
    & $py -B -X utf8 -m "$mod.collect" "$r/$id/v.dll" "$r/$id/formal" --groups dev b1 --sources $data --workers 2
}
& $py -B -X utf8 -m "$mod.transition_maps" $r boardH boardI boardJ --sources $data --workers 1
& $py -B -X utf8 -m "$mod.attack" @dlls --output "$r/attack" --sources $data --workers 1
& $py -B -X utf8 -m "$mod.music" @dirs --output "$r/music.jsonl"
& $py -B -X utf8 -m "$mod.transition_energy" @dlls --output "$r/energy.json"
& $py -B -X utf8 -m "$mod.transition_range" @dlls --output "$r/range.json"
& $py -B -X utf8 -m "$mod.transition_report" $r "$r/summary"
```

[集約値](../../measurements/voicing07/transition/)の配列は特記がなければ基準、H、I、J の順。`transition_maps` は基準の開発用402件について ID、MIDI と録音のハッシュ列を照合する。該当ファイルだけを読み、ペダルも含めて [MAPS の既存解析](../../tools/maps_study.py)と同じ方法を用いる。再ビルドした H の単音983件と演奏402件は、保存済みの H と測定行が全件一致した。`attack` の583件も基準と H がそれぞれ保存済みの合成 SHA-256、誤差と一致した。DLL そのものと DLL のハッシュを含む中間集計のファイルハッシュは再ビルド時に変わりうる。

- `detail.json` は69〜75周辺、MAPS は66〜77を含む奏法別。誤差が小さいほうが実録に近い。`closer_H` は H より誤差が小さい件数、`changed_H` は I、J の順で H と波形が違う件数。`comparison.jsonl` の MAPS は奏法ごとに全件を数える。
- `energy.json` は48 kHz 浮動小数点。20 Hz 高域通過後、打鍵時刻固定で Hann 窓を適用。各群 `mean` の次元は版、時間窓、パワー種別で、値は基準との差（dB）。全体、3.5〜8.5 kHz、同じ窓の全体に対する同比率を記録した。`off30`、`off130`、`off12` は最初の離鍵から30〜120、130〜210、12〜20 ms。反復では離鍵3 ms後にソフト127、12 ms後に速度56で再打、95 ms後に離鍵する。再打を含む窓には次の音も入る。
- `range.json` は64〜80の各鍵で全127速度を0.2秒ずつ合成した。各版につき0〜8、3〜48、40〜120 msの順。隣接差の `key` は高い方、速度差の `velocity` は強い方。打鍵時刻固定の3窓の逆転試験は [従来の強弱検査](../../../tests/dynamics.cpp) への追加。
- H、I、J は個別 CTest の21件に合格。I、J は [check.verify](check.py) を H と比較して44.1、48、96 kHzで実施し、各レートで低音105件一致、連打時のブロック長64対257の最大標本差ゼロ、リセット後の無音を確認した。
