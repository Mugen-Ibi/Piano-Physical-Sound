# R40c　打鍵の仕事とシフト時の硬さ

[事前計画と閾値](../../../../docs/rd07/velocity-coupling-plan.md)。実験用の8音源を同じ R31p の Git アーカイブからビルドする。生産用の構成や既知録音の測定条件に変更を加えない。

## 隔離ビルドと合成試験

Windows x64、Visual Studio C++、Git、CMake、[研究環境](../../../../docs/architecture/research.md)から、リポジトリの直下で実行。作業先と実験名は未使用のものを選ぶ。各段階でプログラムの正常終了を確認して進める。保存済みの実験と同じ MSVC の浮動小数点設定を使用する。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:MKL_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$d = 'artifacts/rd07/dynamic40c/replay'
$id = 'r40c-replay'
$m = 'research.experiments.velocity.law'
& $py -X utf8 -B -m unittest discover -s research/tests -p velocity_law_analysis.py
& $py -B -m "$m.models" "$d/engines" --jobs 2 --parallel 2
foreach ($phase in 'primary', 'rates') {
  & $py -B -m "$m.steps" "$d/engines" "$d/$phase" $phase --jobs 3
  if ($LASTEXITCODE) { throw "steps $phase" }
}
foreach ($phase in 'unshifted', 'observed', 'endpoints') {
  & $py -B -m "$m.sweeps" "$d/engines" "$d/$phase" $phase --workers 2
  if ($LASTEXITCODE) { throw "sweeps $phase" }
}
~~~

- [models.py](models.py) でシフトによる初速低下と有効硬さ低下の圧密指標を切り分ける。Aの変更は幅補正と小数の指令に対する既存の速度補間の**後**に適用する。操作場所を各音源の model.patch に保存する。
- [steps.py](steps.py) は旧 tests/dynamics.cpp の内容をバイト照合して各静的ライブラリとリンクする。無変更のテストで計111万回以上の打撃を実行。テスト自体が返す1は基準違反で、観測に含める。欠落や異常終了は実験を中断する。ケースごとの判定には C++ 上の丸め前の量を使う。6スレッドまでの既定の割り振り。並列ビルドの指定と区別する。
- [initial.cpp](initial.cpp) は試作の Key を直接含む独立の観測器。幅60～140%の全整数、全鍵、全指令、3つのペダル位置で、打鍵直後の初速と方向を調べる。明るさ100%。高音での付随診断は剛壁に対する弾性接触時間の尺度が伸びる回数を数える。実際の弦上の接触持続を示す値ではない。各指定打撃の状態は float を復元可能な9桁で記録する。
- [sweeps.py](sweeps.py) は C ABI で独立に合成。無踏みは各幅88鍵、全踏みは予備試験の5鍵、明るさ50%と150%の両端は幅100%・36鍵・3ペダル位置。各鍵で指令1～127をすべて測る。全信号の保存は行わず、2窓の dB・ピークと波形ハッシュを保持する。[diagnostics.py](diagnostics.py) は無踏みでは C++ と最小・最大、隣鍵差、強弱幅、逆転位置などを照合する。表示10桁の値との照合と二乗和の演算順序差に限り絶対差10⁻⁸ dBまで許容。無踏みで同じ条件の波形は符号付きゼロまで一致を要求する。部分集合での隣鍵比較は番号が連続する場合に限る。部分集合では全鍵に対する平均の合否を出さない。

## 開発録音との比較

[R37d](../README.md) の既知録音と [R32](../../../../docs/rd07/trim-plan.md) の開発録音をローカルで使用する。録音・MIDI・個票の外部提供は行わない。過去の試験と同じ970件すべての入力を再確認する。無踏みが確認できた場合だけ、各同値群の代表で測定する。

~~~powershell
$prior = 'artifacts/rd07/dynamic37/shared-1'
& $py -B -m "$m.audio" "$d/engines" "$d/audio" $prior --jobs 2
foreach ($name in 'control', 'work', 'graded') {
  & $py -B -m research.study run "$id-field-dev-$name" field dev "$d/engines/$name" --workers 2 --backend avx2
  if ($LASTEXITCODE) { throw "field $name" }
}
& $py -B -m "$m.report" $d $id "$d/study.json"
~~~

[report.py](report.py) はネイティブの違反条件と無踏み音響の保留理由を並記する。実測の初打の強弱幅は両端ごとに level と attack を足し、強側から弱側を引いてから実録との絶対誤差を求める。強弱の両端を別々に集計してから差を取る方法とは値が異なる。absolute_impulse の changes は指令、初速等の違い、音声ビットの違い、件数。pairs の differences は初速 m/s、有効硬さ N（1 mm時）、打撃 dB、本体 dB の順に、上側の指令から1つ下の値を引いた差。R40bの逆転位置を抽出した上での対比較は探索的。事前に選んだ未使用資料での追認、または聴取による評価とは区別する。
