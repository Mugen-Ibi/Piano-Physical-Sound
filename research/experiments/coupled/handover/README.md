# R38g　倍精度から単精度へ移す時の比較

[固定した条件](../../../../docs/rd07/handover-plan.md)。再現には同じ版の [R38e と R38f](../precision/README.md) で検査済みの計測フォルダーが必要。単発を先行できる。検証時は同じ計測から別の名前で再集計する。独立したビルド先を指定し、R38e/f のエンジンや記録物には書き込まない。

~~~powershell
$old = "artifacts/rd07/r38e/full1"
$new = "artifacts/rd07/r38g/full1"
$pkg = "research.experiments.coupled.handover"
python -B -m unittest discover -s research/tests -p handover_analysis.py
foreach ($kind in "static","restrike") {
    python -B -m "$pkg.isolate" $old $new $kind --jobs 2
    if ($LASTEXITCODE) { throw "observation" }
    python -B -m "$pkg.report" $old $new $kind "$new/$kind.json"
    if ($LASTEXITCODE) { throw "analysis" }
}
~~~

各 `.switch` の1件は、0起点行番号、0起点移行フレーム、初期エネルギー J、モード数に続けて、各モードの ωq、v、等価質量、打点への射影係数を順に格納する。すべてリトルエンディアンのバイナリ64。起動前に元の実行とデータを確認し、再コンパイルした観測器の荷重列・表全体を照合する。移行のない行は元表の handoff が −1。計測区間で接触を追跡し続けたケースを丸め誤差ゼロとして中央値に含めない。

判定は二進整数グリッドへ揃えた二乗和を使用。浮動小数点だけで求めたときの選択差、非増加判定の不一致も記録。N のエネルギーは「二つの和の差」を「差の積の和」で再計算する。そのため原表の単純一致に代え、モード数と累積スケールから前進誤差の範囲を検査する。P、R の増加は検査エラー。単発・再打・極端な再打、接触則、SIMD 幅の区別を保つ。比較する独立な実験単位の数に幅や同一データの再生回数を加えない。
