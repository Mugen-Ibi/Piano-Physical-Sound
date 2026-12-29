# A10h　最初の打鍵までの省略と演奏中の処理

**両案を保留。** 最初の打鍵までの速度条件はすべて通った。演奏中に期限を超えるコールが増え、複数周にわたる悪化がある。処理時間だけで受動弦の分割依存を解消したとは扱わない。

## 対照と記録

[A10g](receiver-causality.md) の出力照合を通過後、[計時計画](prelude-timing-plan.md)通り研究用の 9508a84 上で実施。2026-12-27 02:08:29 UTC 開始。Windows x64 の論理 CPU 2 で、QPC 10 MHz とスレッドサイクルを使用。空計時は引いていない。事前試験と本測定は別集計。208入力、4版、4周で計3,328試行、1,198,080コール。各版299,520コールは連続処理であり、個々を独立の試行とみなさない。音声デバイスでの定期的な呼出と配送は含まない。

|親からの変更|親との出力相違 / 208|時間とサイクル両方の条件達成|期限超過|新たな超過 / 解消|複数周の警報条件|
|---|---:|---:|---:|---:|---:|
|base → rest|0|64 / 64|1,322 → 1,399|296 / 219|35|
|direct36 → clock|0|64 / 64|1,330 → 1,389|264 / 205|34|
|base → direct36 参考|43|0 / 64|1,322 → 1,330|239 / 231|52|

対象4入力について各幅で8条件の対変化率中央値を集約した。以下は時間の p50 の変化率、単位 %。負が短縮。条件別に時間・サイクルの両方で −5% 未満を要求した。上記43件は A10d 由来の受動弦処理を変えた比較。前奏の省略を追加した2対の判定と区別する。

|対象|rest SSE2|rest AVX2|clock SSE2|clock AVX2|
|---|---:|---:|---:|---:|
|無操作|−45.38|−29.00|−46.00|−29.87|
|無発音と操作|−45.39|−29.16|−46.16|−29.84|
|事前に踏み込み|−69.35|−48.14|−69.58|−48.82|
|操作の反復|−68.80|−47.82|−69.04|−48.58|

## 演奏中の結果と次の検査

- rest は超過の純増が周ごとに +14、+7、+29、+27 件。96 kHz SSE2 の127フレームで563→628件。clock は +9、+12、+40、−2 件で、同レート・同幅の192フレームは381→429件。時間とサイクルの変化率は超過を相殺しない。
- [事後の対応付け](../../research/measurements/architecture/a10h-pairs.json)では rest の超過追加296件中233件にイベントがなかった。clock は264件中199件。[独立した検算](../../research/benchmarks/receiver/review10h/README.md)の事前に打鍵済みの6入力では、初打前の省略を一度も使わないにもかかわらず、rest で618→704件、clock で645→678件。候補と親の順序ごとにも差が出た。実行順、打鍵後の処理順の変更、コード配置、割込みの寄与は分離できていない。
- entry の初打コールでは全版で超過なし。96 kHz、AVX2、127フレームで位相0と3の各4観測では rest は +8.44%、+8.03%、clock は +6.72%、+6.05%。専用の初打判定、続く4コール、親と処理順を揃えた共通実装と同一 DLL 内の自己対照を次の候補にする。現行 3433956 や別機種への外挿はしない。

## 再現

[集計とハッシュ](../../research/measurements/architecture/a10h-prelude.json)、[正式な計時列・入力・実行環境](../../research/measurements/architecture/a10h-calls.zip)。圧縮した3ファイルの復元と、独立検算によるローカル原本とアーカイブの結果の一致を確認。次のコマンドは標準ライブラリだけで測定原本を再読込し、条件順、版、周、呼出、イベント、出力ハッシュの再現と超過などを検査する。Python 3.11 以上を使用。

~~~powershell
python -B -X utf8 research/benchmarks/receiver/review10h/recount.py --archive
~~~

ローカルの原本は `artifacts/architecture/prefix/fg1` と `h1`。以下の最初の3行は新しい試験用の例で、最後の measure には他の転送、ビルド、計測を止めた専用枠が必要。既存の h1 の再集計には report の行だけを新規の出力先に対して使う。summary と detail、事後集計はそれぞれ2回の出力が完全一致。prelude_pairs は登録した h1 の証跡専用。

~~~powershell
$p = 'artifacts/research-env/Scripts/python.exe'
$d = 'artifacts/architecture/prefix/fg1'
$o = 'artifacts/architecture/prefix/new-run'
& $p -B -X utf8 research/benchmarks/receiver/prelude.py prepare $d $o
& $p -B -X utf8 research/benchmarks/receiver/prelude.py check $d $o
& $p -B -X utf8 research/benchmarks/receiver/prelude.py measure $d $o --exclusive
& $p -B -X utf8 research/benchmarks/receiver/prelude_report.py $d $o "$o/report"
$o = 'artifacts/architecture/prefix/h1'
& $p -B -X utf8 research/benchmarks/receiver/test_pairs.py
& $p -B -X utf8 research/benchmarks/receiver/prelude_pairs.py $d $o "$o/report/new-count.json"
~~~
