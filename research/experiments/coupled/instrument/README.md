# R38c・d　独立した音源上の打撃と出力

[判定結果](../../../../docs/rd07/coupled-engine.md)・[数値の事前計画](../../../../docs/rd07/coupled-engine-plan.md)・[音響の事前計画](../../../../docs/rd07/coupled-audio-plan.md)。このディレクトリと同階層の分析器は研究用で、インストールするエンジンに依存性を追加しない。撤回には新しい楽器を生成せず R31p をそのまま使えばよい。

## 単発と負荷の経路

- [variants.py](variants.py) が Git の3433956から engine を取り出す。変換した箇所と初期の文字列は各作業先の start.json に残る。生成したソースは研究用のヘッダーに依存しない。対照の差分は空。
- [transport.inc](transport.inc) は各モードの平衡座標と荷重に対する応答を準備する。A は減衰付き回転を用い、定常変位と自由応答の差を展開して桁落ちを避ける。B は中央に無損失回転を置く。[contact.inc](contact.inc) では荷重0と単位荷重の相対変位で非線形問題を1変数にし、[advance.inc](advance.inc) で実際の力を適用する。状態の所有者は各鍵。オーディオ出力に追加の正規化は行わない。
- [capture.py](capture.py) が別の実行物として [probe.cpp](probe.cpp) を組み立てる。ソースの静的な読み込みによる診断。実際の Key::step の前後で座標・速度と力を記録する。通常の C ABI での読み出しは別に [blocks.py](blocks.py) と [audio.py](audio.py) で検査する。測定器の中で行う確保や入出力は試作 DLL に含まれない。
- [measure.py](measure.py) が元の倍精度解、実験音源ごとの荷重列および実現したエネルギーを突き合わせる。[proof.py](proof.py) は試作、元の試験、ブロックの切り方、回帰記録の識別と集約を行う。ハッシュは事故検出用。署名や外部からの証明には使わない。

## 再現

Windows x64、MSVC、CMake、Git、[研究環境](../../../../docs/architecture/research.md)。リポジトリ直下で実行する。`$d`、`$id` は毎回未使用のものを選ぶ。例の `$reference` は [R38a](../../../../docs/rd07/coupled.md) を再現したディレクトリ。`$control` は [R31p](../../../../docs/rd07/attack-result.md) の保存済みの全鍵データ。手元にない場合は3433956で独立にビルドした共有ライブラリに research/benchmarks/engine_grid.py を実行する。原版の作業先は artifacts/rd07/r38/full1。次の各段階を成功確認後に進める。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:MKL_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$reference = 'artifacts/rd07/r38/dynamic'
$control = 'artifacts/architecture/p31/grid.json'
$d = 'artifacts/rd07/r38/full-replay'
$m = 'research.experiments.coupled.instrument'
$models = 'control','A1','B1','A3','B3'

& $py -B -m "$m.variants" "$d/engines" --jobs 3
& $py -B -m "$m.capture" "$d/engines" "$d/probes" --jobs 2
& $py -B -m "$m.measure" "$d/engines" "$d/probes" $reference "$d/audit.json"
& $py -B -m "$m.blocks" "$d/engines" "$d/blocks.json"
New-Item -ItemType Directory -Path "$d/grid" -ErrorAction Stop
foreach ($name in $models) {
  & $py -B research/benchmarks/engine_grid.py "$d/engines/$name/build/Release/atelier_engine.dll" "$d/grid/$name.json"
  if ($LASTEXITCODE) { throw "格子試験 $name" }
}
& $py -B -m research.framework.regression "$d/engines" "$d/check" @models --jobs 3
~~~

最後のプログラムは独立のソースツリーで CTest を無変更で実行する。失敗があっても他の楽器の判定を続け、失敗を保存してから非ゼロで終了する。4案とも hammer で失敗した。出力がそろったら結果を集計する。

~~~powershell
& $py -B -m "$m.proof" $d $control "$d/check" "$d/blocks.json" "$d/grid" "$d/windows.json"
& $py -B research/experiments/coupled/restrike/replay.py
~~~

2行目は別の静的ライブラリと生の座標の[保存記録](../restrike/measurements.zip)を使う。Python標準ライブラリのみ。48桁十進数で独立に求根し、第4打の2標本と上限試験128標本を両幅・5案で検証する。検査器の入力と生成ソースもアーカイブ内。内部の元の run.py は原環境・原パス向けで、保存された値の再計算には不要。[丸め補償の追加検査](../rounding/README.md)も別に行う。

## 開発音響の再現

[事前計画](../../../../docs/rd07/coupled-audio-plan.md)に従い、数値の追加診断と違反の調査を行ってから実行する。使用する録音の条件と作業先は [R37d](../../velocity/README.md) と同じ。非営利のローカル研究に限定。未使用資料を含めず、録音・MIDI・各録音の個票を配布しない。field には Iowa と Plath の既知の開発録音を使う。

~~~powershell
$id = 'R38d-replay'
$prior = 'artifacts/rd07/dynamic37/shared-1'
& $py -B -m "$m.audio" $d "$d/sound" $prior --jobs 2
foreach ($name in $models) {
  & $py -B -m research.study run "$id-field-dev-$name" field dev "$d/engines/$name" --workers 2 --backend avx2
  if ($LASTEXITCODE) { throw "field $name" }
}
& $py -B -m "$m.report" $d "$d/sound" $id "$d/study.json"
~~~

判定結果では signed、absolute、both、both_worse、erb、sensitivity の順序は instruments。delta は実録を先頭に加えた順序。short には R37d の S と K を追加した。同じ合成で処理する区間長を揃えるため、短い記録はグランドの3秒を冒頭620 msで切ってから再度フィルターを通した。R37d のBは常に元の長さで全個票を照合。再測定後は音声ハッシュや数値を比較する。作業先、ビルドの識別と時刻は異なるので、異なる実験の報告書全体のバイト一致は仮定しない。
