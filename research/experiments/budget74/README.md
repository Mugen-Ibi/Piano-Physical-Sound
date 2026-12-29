# R74　シフトを伴う同時打鍵

[事前計画](plan.md)・[既存の4鍵計算](../budget07/README.md)。比較元は 43b5a7b。別の計時を行った A と B は各回とも同じ基準 DLL と対にして比べた。

**B（d2c8ba1）を統合候補とする。** [計測表](../../measurements/budget74/gate.json)。シフトと速度が変わる88鍵の打鍵サイクルは3.11%短縮。許容時間内に収まらない打鍵への対策としては不十分。通常の8鍵や単音で全体の高速化は確認できない。A は棄却。

## 最終案 B

|kHz・鍵数・条件|打鍵サイクル|打鍵中央値 (µs)|全体サイクル|期限超過 / 8,192|
|---|---:|---:|---:|---:|
|96・88・交互混速|-3.11%|877.15→825.7|+0.38%|341→317|
|96・88・シフト127混速|-8.86%|922.2→832.35|-1.34%|386→364|
|96・88・シフト127速度70|-17.56%|801.35→662.25|-1.41%|276→73|
|96・88・シフトなし混速|+0.85%|800.0→809.0|+0.89%|265→274|
|96・88・シフトなし速度70|+0.61%|626.95→631.5|+0.60%|31→34|
|96・88・保持|—|—|+0.17%|6→5|
|48・8・交互混速|-3.83%|129.5→124.4|+0.28%|0→0|
|48・8・シフト67混速|-5.79%|136.25→126.0|-0.37%|0→0|
|48・8・シフト127混速|-6.96%|136.9→126.5|-0.50%|0→1|
|48・8・シフトなし速度70|-0.41%|95.5→95.55|-0.83%|0→0|
|48・1・シフトなし速度70|+3.19%|28.0→28.1|+2.44%|0→0|

- 主試験の打鍵は基準先行で−2.06%、試作先行で−3.25%。シフト側は−7.14%（910.75→844.6 µs）、離した側は+0.79%。打鍵と次のブロックは両版とも128打すべて超過。次の第2ブロックで67→45件、第3〜6ブロックで9→7件（サイクル+0.76%）。シフト127混速の第3〜6ブロックには9→17件の悪化が残った。単音の全体時間中央値は両版20.1 µs。B の DLL は704,512→723,456バイト。
- Ryzen 7 260、Windows、MSVC 19.52 Release、AVX2。2026-12-29 UTC、A は15:56:30〜15:57:23、B は16:00:15〜16:01:07。[既存の計測器](../budget07/probe.cpp)から[入力を追加](probe.py)。各対で順を逆転し、8対各1,024ブロック、計時外の100ブロックで温めた。各対でブロックの平均スレッドサイクルの変化率を求め、8対の中央値を表示。経過時間は全ブロックの QPC 計測。各対でPCM・状態を照合。外れ値除外なし。実機再生、他機種や他処理との競合下での保証なし。
- kind 0 保持、1 固定70、2 交互混速、3 は3半音間隔、4 は末尾打鍵、5 はシフトなし混速、6 は127混速、7 は127固定70、8 は交互固定70、9 は67混速。4 は打鍵イベントを含むブロックの次に負荷が集まるので post1 を参照。

## 何が重いか

[初回の8対](../../measurements/budget74/paired.json)。96 kHz、64フレームの許容時間は666.67 µs。88鍵同時再打のうち打鍵開始ブロックの経過時間中央値。各条件128打、交互の各内訳は64打。

|CC67|速度70 基準→A (µs)|混速 基準→A (µs)|
|---|---:|---:|
|0固定|631.7→626.3|816.95→816.35|
|127固定|826.15→683.65|935.7→850.75|
|交互の0側|777.65→796.95|818.5→811.8|
|交互の127側|945.3→828.4|923.7→852.35|

- 速度を変えるだけで基準の打鍵は約185 µs長く、CC67の交互入力も離した側に負荷が残る。打鍵のたびに出力の色が変わると、先に鳴った弦の残振動と今回の打撃の寄与を部分音群ごとに追う。加えて、4鍵で荷重計算の反復回数が揃わなくなる。
- [主弦だけの回数](../../measurements/budget74/before.csv)。96 kHz、8打分。速度70・CC67=0 では追跡中の部分音群の更新は0、反復中の既に停止したレーンは3,643 / 126,104。混速・0固定では278,960回、30,996 / 140,896。速度70・交互の0側では279,052回、1,739 / 123,604。最後の条件はレーンの無駄が少なくても重い。追跡、反復、打撃の違いによる費用の割合までは分からない。
- [A](weighted.patch) は2本弦・3本弦のシフト時にも4鍵を組む。組内の重みは異なってよいが、全弦が等しい重みの鍵は混ぜない。鍵ごとの打点予測・注入・圧縮への投影と、損失ゼロの更新順を保つ。4鍵をまとめるのは元の荷重求解で、べき乗・停止判定・合成順は共通。新しいスレッド、待ち時間、確保なし。
- ただし[混速・交互の127側](../../measurements/budget74/after.csv)のAは打鍵ブロックで29,959 / 138,148、第3〜6ブロックで104,886 / 205,852レーンが空く。終了したレーンでも入力を1にしてべき乗を呼ぶ。打鍵が速くなっても第3〜6ブロックの超過が11→31件に増えた。B は組を作るときに圧縮が負の重み付き鍵を単独計算に残す。[同じ区間](../../measurements/budget74/gap.csv)の空きは28,927 / 67,284に減った。これらは別ビルドの回数で、単独計算と4鍵計算の速度差を回数だけでは判定しない。

## 検査

- [A](../../measurements/budget74/checks.json)と[B](../../measurements/budget74/gap-checks.json)はそれぞれ AVX2・SSE2 各4レート、7,337,328ステレオフレームの全バイトと公開状態が基準に一致。[B の追加検査](../../measurements/budget74/split.json)は打鍵ごと・鍵ごとに重みを変える12鍵、1・7・31・64・145・257標本分割で196,608フレーム。各分割で基準と比較。異なる分割同士を同値と仮定しない。B で hammer と simd の CTest 通過。simd は88.2 kHzと鍵ごとに異なるシフトの和音を追加。
- [C++ API の観察検査](../../measurements/budget74/passages.json)。48 kHz の「光の綾」（シフトあり）と「糸車」（冒頭はなし）各冒頭4秒、96 kHz の12鍵同時再打16回。AVX2で各版8回、観察は切・入・入・切の順を2周。音は各版で全8回一致し、基準・A・B 間でも449,536フレームが一致。各演奏後に読み出した全鍵の有効な荷重標本と統計、計164件の公開値169,336バイトも一致。構造体そのままでは初回に各レコードの余白2バイトに差が出たため、公開フィールドのみ書き出し直して再照合した。時間には観察の記録を含み、読み出しや画面描画は含まない。観察の有無でのサイクルは演奏冒頭からの合計、各4回。B の観察あり対なしの中央値比は順に−0.48%、−1.61%、+3.22%。小差の因果は不明。版間の時間比較用に交互実行したものではない。

## 再現メモ

この研究記録のコミットで実行。PowerShell 7、MSVC と Clang 23、Python と NumPy。計測では基準 DLL と lib を退避して同じビルドディレクトリで順に作成した。以下では別ツリーで同等の構成を用意する。基準、A、B が順に before、after、gap。回数用は計時用と別に Clang でコンパイル。CSV の保存対象は交互127側の8ブロックとその他の偶数回の先頭ブロック。follow は追跡、mix はそのうち正の荷重、rounds は4鍵の反復、idle は反復内で無効なレーンの延べ数。

~~~powershell
$d='research/experiments/budget74'
$patch=(Resolve-Path "$d/weighted.patch").Path
git worktree add --detach artifacts/base 43b5a7b
git worktree add --detach artifacts/a 43b5a7b
git -C artifacts/a apply $patch
foreach ($v in 'before','after','gap') {
    $src=@{before='artifacts/base';after='artifacts/a';gap='.'}[$v]
    cmake -S $src --preset verify -B "artifacts/b-$v"
    cmake --build "artifacts/b-$v" --config Release --target atelier_engine --parallel 2
    Copy-Item "artifacts/b-$v/Release/atelier_engine.dll" "artifacts/$v.dll"
    Copy-Item "artifacts/b-$v/engine/Release/atelier_core.lib" "artifacts/$v.lib"
}
cmake --build artifacts/b-gap --config Release --target atelier_score simd_test hammer_test --parallel 2
ctest --test-dir artifacts/b-gap -C Release -R '^(simd|hammer)$' --output-on-failure
python -B "$d/probe.py" artifacts/probe.cpp
clang++ -std=c++20 -O2 -Iengine/include artifacts/probe.cpp -o artifacts/probe.exe
foreach ($v in 'after','gap') {
    python -B -m research.experiments.budget07.verify artifacts/before.dll "artifacts/$v.dll" "artifacts/$v-check.json"
    artifacts/probe.exe artifacts/before.dll "artifacts/$v.dll" 8 1024 14 2 > "artifacts/$v.csv"
    python -B -m research.experiments.budget74.report "artifacts/$v.csv" "artifacts/$v.json"
}
python -B -m research.experiments.budget74.split artifacts/before.dll artifacts/gap.dll artifacts/split.json
python -B "$d/count.py" artifacts/counters
clang++ -std=c++20 -O2 -Iengine/include -Iapplications -c "$d/passage.cpp" -o artifacts/explicit.obj
foreach ($v in 'before','after','gap') {
    clang++ -std=c++20 -O2 -ffp-contract=off -mavx2 -DATELIER_WIDE "-DBANK=`"$v.inc`"" -Iengine -Iartifacts/counters "$d/count.cpp" -o "artifacts/counters/$v.exe"
    & "artifacts/counters/$v.exe" > "artifacts/counters/$v.csv"
    clang++ artifacts/explicit.obj "artifacts/$v.lib" artifacts/b-gap/applications/Release/atelier_score.lib -o "artifacts/explicit-$v.exe"
    & "artifacts/explicit-$v.exe" "artifacts/explicit-$v.pcm" "artifacts/explicit-$v.bin" > "artifacts/explicit-$v.csv"
}
python -B "$d/fields.py" artifacts artifacts/passages.json
~~~
