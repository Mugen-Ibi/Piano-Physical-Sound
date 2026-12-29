# A10e〜h　受動弦の因果性、演奏開始までの処理

[A10e](../../../docs/architecture/prefix-plan.md)・[A10f/g](../../../docs/architecture/receiver-causality-plan.md)・[A10h](../../../docs/architecture/prelude-timing-plan.md)

Windows x64、SSE2・AVX2、MSVC、CMake、研究用 Python と NumPy。全工程で生成先を新しくし、途中で失敗した場合に同じ場所でやり直さない。判定に録音や聴取は使わない。

## 公開 API の過去部分

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:MKL_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$here = 'artifacts/architecture/prefix'
& $py -B -m unittest discover -s research/tests -p prefix_analysis.py
& $py -B -m research.experiments.prefix_suite "$here/check1"
& $py -B -m research.experiments.prefix_suite "$here/check1" --audit
~~~

[検出と出力比較](../prefix.py)には個別のバイナリと結果のパスを指定できる。上の[一括検査](../prefix_suite.py)は記録された R31p、R39q、[A10d](../../benchmarks/receiver/README.md) の base、direct のオリジナル4版に対する手順。改めてビルドする場合は `--new-builds --r31p ... --r39q ... --base ... --direct ...` で指定。各ファイルの SHA-256 を示し、以前のハッシュと違う場合は original が false になる。

- t は CC64 を送る絶対フレーム、cut は空の初期状態で測った最初のリフトが正になる時刻を加えたもの。k 番目に起きる変化を検査するとき k 番目の出力は比較する過去に含めない。内部の位相はこの CC64 からの距離。full はそのまま、split は cut で C ABI の呼出を終え、次の呼出で後半も生成した波形。packet は cut に CC67=0 を追加。フレーム数は一致。
- count は値の違いがある float の数。±0 の差も含む。first と last は0開始の絶対フレーム。peak と rms は比較範囲の左右の絶対差最大と二乗平均平方根。無音打鍵の対照でもペダル機構そのものは鳴る。差が発生する閾値の物理的正しさや可聴性は評価しない。

## 内部の対照と出力不変性

~~~powershell
$m = 'research.experiments.receiver'
$run = "$here/q1"
& $py -B -m unittest discover -s research/tests -p receiver_analysis.py
& $py -B -m "$m.models" "$run/engines" --jobs 2 --parallel 2
& $py -B -m "$m.isolate" $run --jobs 1 --parallel 2
& $py -B -m "$m.isolate" $run --out "$run/replay.json"
& $py -B -m "$m.prelude" $run
~~~

- [隔離ビルド](models.py)は 9508a84 の engine を抽出。A10d の保存済み direct.diff は文脈も一致する場合だけ再適用し、再作成された差分のハッシュも検査する。base、閾値だけを変えた low、固定クロックの direct24 と direct36、停止を省く off、base と direct36 の最初の打鍵前の処理を変えた rest と clock の7版を比較する。計算中の品質切替は行わない。
- [内部測定](isolate.cpp)は全長64フレーム。closed はリフトなし、full は後半にリフト、split は full と同じリフトでその手前で呼出を分ける。各状態を記録した states.f32 はリトルエンディアン、1,152条件×3試行×130個。最初の128個は受動弦の全鍵の圧力、低音駒への重みを掛けた圧力を時間順に交互に並べる。末尾2個は与えた第1モードの変位と速度。future は closed 対 full のリフト前、prefix と suffix は split 対 full の各部分、final は同じ2試行の末尾2個。初期状態の注入は実験内だけ。状態を直接指定するため公開 API からの到達可能性を意味しない。
- [再集計](isolate.py)は入力、ビルド、測定器、全出力の識別情報を検査する。幅間では同じ入力の3試行すべての130要素を照合。負の対照で差が出た場合は negative の通番を0開始で grid.txt に対応させる。再計算結果は receiver.json と replay.json で比較する。
- [最初の打鍵まで](prelude.py)は同一の MIDI 指令を各親と候補へ与える。48 kHz以外でも最小1フレームで検査する。1フレーム単位の分割は2,049フレームまでの短い試験に限定。各264比較で全サンプル、診断状態、設定を照合。発音を残した後に同じエンジンで再初期化した場合も検査する。さらに A10e の64試験の full・split・packet を親と照合する。この段階では処理期限の短縮を主張しない。

## 速度試験

全件一致した親・候補を組にして [既存の A10](../../benchmarks/tail/README.md) の測定ループで試す。A10d で使った入力の160条件は展開した予定表と全イベントを照合する。下記のうち measure は同じ実験先で1回だけ、他のビルド、試験、大容量転送をすべて止めてから行う。

~~~powershell
$stage = "$here/measure1"
$tool = 'research/benchmarks/receiver/prelude.py'
& $py -B research/benchmarks/receiver/test_prelude.py
& $py -B $tool prepare $run $stage
& $py -B $tool check $run $stage
& $py -B $tool measure $run $stage --exclusive
& $py -B research/benchmarks/receiver/prelude_report.py $run $stage "$stage/report"
~~~

録音や評価用データは使わない。測定中の DLL とスクリプトの変更は厳禁。実験先の A10 に入力、lock、照合用と計時用の原本を保存。done.json に両方の全原本のハッシュを記録する。[集計器](../../benchmarks/receiver/prelude_report.py)は同じ4周、試験対象、処理時刻、カウンタ、全イベントを突き合わせる。summary.json の primary は4入力×2幅の変化率、warnings は合算4周の警報、repeated は2周以上の警報。detail.json は各周と合算で各条件・版・区間を対比する。時間の単位は µs。再生の無欠落や将来の速度の保証には使わない。
