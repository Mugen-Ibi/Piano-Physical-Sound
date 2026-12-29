# R38k　打弦後の自由振動での倍精度状態

[事前計画](precision-tail-plan.md)。**3案とも測った条件で元の倍精度版と一致した。** D1/D3 に残る実録との誤差、旧 hammer の失敗、複雑な譜面の時間切れはこの検査では解消しない。演算コストと切替時の負荷を別に検査する。

## 所有権と処理の範囲

接触の探索中は荷重が0の標本も含めて D の処理を使う。探索終了の次の標本から、L1 はスカラーで自由回転、共通損失、ダンパーを1部分音ずつ処理する。V1、V3 は同じ回転をベクトルで、倍精度の2または4部分音ずつ処理する。接触係数への投影とゼロ荷重の応答係数の再計算を省く。回転、ダンパー適用後に符号付きゼロを含む場合は該当する部分音に限り元の更新式を通す。補助振動は常に元の式を使う。

|条件|座標の正本|読出しと更新|
|---|---|---|
|生成・停止・終端後|初期化済みの Group|倍精度の記憶は無効。次の打鍵で取り込む|
|接触中の全案と L1 の自由振動|mechanical|単精度の Group も毎標本更新。再打では残存する倍精度の弦から初期位置を求める|
|V1・V3 の自由振動|precise かつ freeActive のときだけ packed|最初の自由標本で各部分音を転記。Group に丸めて放射等に渡す。再打の直前に mechanical へ戻してから新しい重みを適用|

V は両方の領域を確保する。96部分音 × 4軸 × 2座標 × 8バイトで1鍵6,144バイト、88鍵で540,672バイトが別に必要。フラグやアラインメントを含むオブジェクトサイズと実測メモリは別項。指令強度、負荷、ポリフォニーで精度、部分音数、打鍵順序を変更しない。

## 検査結果

|候補 / 対照|片幅での単発 / 再打|両幅の観測 CSV、荷重ファイルの不一致|公開 API の分割不一致 / 216|一括出力と親のハッシュ差 / 24|
|---|---:|---:|---:|---:|
|L1 / D1|3,432 / 1,188|0|0|0|
|V1 / D1|3,432 / 1,188|0|0|0|
|V3 / D3|3,432 / 1,188|0|0|0|

- [観測の識別子](../../research/measurements/rd07/precision-tail-observations.json)。R38e/f の初回の各幅と比較した。V は観測器で現在の所有者から座標を読み出す部分だけ変更。R38e で測った力、エネルギー、実座標の残差、接触時刻、再打の受け渡しを含む全 CSV と荷重列を検査。全原本を再照合し再集計ファイルの SHA-256 が `3b5f7e2b333aa29fb98e1753cf2237bb27366d4f119b35908eba6f463e038535` で一致。
- [公開 API](../../research/measurements/rd07/precision-tail-public.json) は48、44.1、88.2、96 kHz、2幅、制御3組、分割9通り。192 kHz の拒否も検査。丸め前の float32 出力で±0まで比較。
- [別実装による全鍵検査](../../research/experiments/coupled/free_state/README.md)・[保存した検査結果](../../research/measurements/rd07/precision-tail-state.zip)。全組で通常6,680,256標本と合成境界33,792標本。左右・ブリッジ等の出力、内部の接触、弦、ダンパー、端点と再打の座標にビット差なし。初打終了は14～529標本。48 kHz、最近接偶数丸め、FTZ/DAZ なし、寿命を短縮した境界を含む。自然終端の全種類や異なる丸め方向での一致、他の命令セットは未確認。複数の検査は同じ実装・コンパイラを共有し、観測数を独立な統計標本とみなさない。

## 再現方法

Windows x64、MSVC Release、SSE2 と AVX2。R38e/f の原本を保持し、専用の新規フォルダーに出力する。full1 は初回のビルド。未使用の定数と同名の変数に関するコンパイラ警告を修正後、full2 を新規ビルドして検証した。以下は測定例。最後の2行は実測の full2 と check1 の再照合例。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$m = 'research.experiments.coupled.free'
$e = 'artifacts/rd07/r38e/full1'
$d = 'artifacts/rd07/free38/new-run'
& $py -B -X utf8 -m "$m.variants" "$d/engines" --parallel 2 --jobs 2
& $py -B -X utf8 -m "$m.observe" $d $e --output "$d/obs.json"
& $py -B -X utf8 -m "$m.public" $d $e
& $py -B -X utf8 -m "$m.public" artifacts/rd07/free38/full2 $e --replay
& $py -B -X utf8 research/experiments/coupled/free_state/verify.py check1
~~~

observe に --replay と未使用の --output を指定すると同じ記録から再計算できる。ヘッダー、実験条件、観測器、バイナリ、スクリプト、測定ハッシュを照合する。既存結果を再利用して計時結果を推定しない。
