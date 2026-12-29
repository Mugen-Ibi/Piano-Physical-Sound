# V07　開発比較の追試

[結果と解釈](README.md)・[測定表](../../measurements/voicing07/)。Windows 11 x64（26300）、MSVC 19.52.37032 Release、AVX2、CPython 3.13.14、NumPy 2.4.6、SciPy 1.17.1。以下は PowerShell 7 用。解析側は 421bfbd の版を使用し、**リポジトリのルートから実行する**。作業ごとに空の出力先を用いる。出力は実験用で配布対象外。

## 再ビルドと演奏

```powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$r = 'artifacts/repeat'
New-Item -ItemType Directory -Path $r | Out-Null
foreach ($entry in @(@('base','3516f18'), @('boardG','ad710aa'), @('boardH','c6e5b90'))) {
    $id = $entry[0]
    $src = "$r/trees/$id"
    $dst = "$r/$id"
    git worktree add --detach $src $entry[1]
    Push-Location $src
    try {
        cmake --preset verify
        cmake --build --preset verify -j 3
        ctest --preset verify -j 2 -E 'repertoire|cli|dynamics'
    } finally {
        Pop-Location
    }
    New-Item -ItemType Directory -Path $dst | Out-Null
    Copy-Item "$src/build-verify/Release/atelier_engine.dll" "$dst/v.dll"
    Copy-Item "$src/build-verify/Release/atelier.exe" "$dst/atelier.exe"
    & "$dst/atelier.exe" render examples/steps.piano "$dst/steps.wav"
}

foreach ($id in 'boardG','boardH') {
    $exe = "$r/trees/$id/build-verify/Release/dynamics.exe"
    foreach ($rate in 44100,48000,96000) { & $exe $rate 0 100 }
    foreach ($dyn in 60,140) { & $exe 48000 0 $dyn }
    foreach ($soft in 64,127) { & $exe 48000 $soft 100 }
}
```

V07 個別の CTest は G、H 各21件で、強弱全域は上記の専用コマンドで別途実行した。製品統合後の全テストとは範囲が異なる。新規ビルドはツールやパス、タイムスタンプによって DLL の SHA-256 が異なりうる。音は `steps` の WAV と単音の `synth`、数値は各表の対応列を比較する。

## 解析

[既存の手順](../../../docs/rd07/plan.md)で利用権と開発用録音が揃っている環境のみ。録音を保管しているルートを `$data` に指定し、出力先はその配下に置く。参照するのは `build-grand/ref/plath`、`build/reference`、`build-rd-ref/bivib/open`、`build-rd-ref/maps`。ダウンロード機能は使わない。録音がない場合も `music`、`check` は実行できる。

```powershell
$py = (Resolve-Path artifacts/research-env/Scripts/python.exe).Path
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:PYTHONPATH = '.;research/tools'
$data = (Get-Location).Path
$mod = 'research.experiments.voicing07'
$base = "$r/base/v.dll"
$g = "$r/boardG/v.dll"
$h = "$r/boardH/v.dll"
& $py -B -X utf8 -m "$mod.music" "$r/base" "$r/boardG" "$r/boardH" --output "$r/music.jsonl"
foreach ($run in 1,2) { & $py -B -X utf8 -m "$mod.check" $base $h "$r/cost$run.json" }
foreach ($id in 'base','boardG','boardH') {
    & $py -B -X utf8 -m "$mod.collect" "$r/$id/v.dll" "$r/$id/formal" --sources $data
}
& $py -B -X utf8 -m "$mod.report" $r "$r/comparison.jsonl" base boardG boardH
& $py -B -X utf8 -m "$mod.attack" $base $g $h --sources $data --output "$r/attack"
& $py -B -X utf8 -m "$mod.bands" $base $g $h --sources $data --output "$r/bands.json"
```

- [比較表](../../measurements/voicing07/comparison.jsonl)は基準、A〜G。[追加表](../../measurements/voicing07/limits.jsonl)は P、H。`maps` が null の C・E・F は MAPS を測定していない。`collect` の `--groups dev b1` に相当する。
- [発音](../../measurements/voicing07/attacks.jsonl)は1行目が基準、A〜G、2行目が基準、P、H。配列は各行でコマンドに渡した DLL の順。新たに出す `attack/attack.json` は上記の例なら基準、G、H の3列になる。`details.json` は照合用に手元に残す。[周波数帯](../../measurements/voicing07/bands.json)の凍結版は基準、P、G、H の順。P を作った場合は `bands` の基準と G の間に P の DLL を加える。
- [演奏](../../measurements/voicing07/music.jsonl)は基準、G、H の順。[負荷](../../measurements/voicing07/cost.jsonl)は H 対基準で2回分。計時は他の測定と同時に実行しない。[強弱](../../measurements/voicing07/dynamics.jsonl)は各実行の JSON に `id` を加えたもの。

## 見送った案の復元

[試作](../../measurements/voicing07/models.jsonl)と[追加案](../../measurements/voicing07/limits-models.jsonl)の各行は、`parent` に対する `patch` を持つ。3516f18 から A→B→C、C から D と E に分岐し、E→F→G、G から P と H に分岐する。P だけなら ad710aa の新しい作業ツリーを作り、次を適用して上記の手順でビルドする。

```powershell
$src = "$r/trees/boardP"
git worktree add --detach $src ad710aa
$row = Get-Content research/measurements/voicing07/limits-models.jsonl |
    ForEach-Object { ConvertFrom-Json $_ } | Where-Object id -eq boardP
$p = (Join-Path (Resolve-Path $r) 'boardP.patch')
[IO.File]::WriteAllText($p, $row.patch, [Text.UTF8Encoding]::new($false))
git -C $src apply $p
```

`files` はソースを UTF-8、改行 LF とした SHA-256。復元時に親ごとの差分を順に適用し、3ファイルの内容を照合した。

[予備比較](../../measurements/voicing07/pilot.json)は 3516f18 に別の `patch` を一度だけ適用する。試作専用の環境変数を開いた新規プロセスごとに `pilot` 各条件の `controls` だけ設定し、ロード前に他の条件からの値を残さない。参照は `field_study.entries` の dev と b1 の鍵番号57以上、B1 はさらに鍵番号を3で割った余りが1以外の速度34、78、100、111。参照の読み取りは `field_study.read(path, seconds=4)`、合成音は `research.framework.native.Engine.tone(key, velocity, 2.5)` の48 kHz浮動小数点出力。両者を `field_study.align` で揃え、[attack.py](attack.py) の `spectra` の要素 [1, 0] を引き、鍵番号76〜99かつ速度91以上で録音群別に絶対値を平均する。この予備比較の設定は製品に含まれない。
