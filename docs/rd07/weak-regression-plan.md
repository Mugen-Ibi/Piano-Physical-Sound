# R44e　強弱の変更に対する元の回帰試験

2026-12-27 03:57 UTC、各案の通常ビルドと全回帰の前に固定。[R44b](weak-response.md) の対照と、追試の主案 curve・比較案 joint に限定する。移植先の通過条件と音響面の判断を分け、過去の不合格、特定の鍵での悪化や聴取の結果を上書きしない。

- Windows x64 Release、共通の [回帰実行環境](../../research/framework/regression.py)。元の 3433956 からアプリケーション・CLI・テスト・譜面を共通で展開し、隔離した元のモデルを照合して差し替える。3案の順は control、curve、joint。並列数2、テストは各24件を1度ずつ。専用の計時ではなく、並列作業中の検査を許容する。結果から速度差を推定しない。
- 全ての失敗と未実行を保留とする。成功には共通の全24件と原本の再照合を求める。過去の試験が測らなかった強度・音域まで合格を一般化しない。音の変化が意図的な場合も既存の受入れ範囲を変更しない。予期した効果と実際の失敗を分けて調べる。
- [R38m](free-timeout-plan.md)と同じ集計器を使い実行物、ハッシュ、CMake 条件、ハーネス、JUnit とログを照合し、失敗のメッセージを残す。

~~~powershell
$p = 'artifacts/research-env/Scripts/python.exe'
$e = 'artifacts/rd07/weak44/full1/engines'
$d = 'artifacts/rd07/weak-check44/new'
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = $env:PYTHONDONTWRITEBYTECODE = '1'
& $p -B -X utf8 -m research.framework.regression $e "$d/check" control curve joint --jobs 2
# 非ゼロの際は全案の記録と失敗を確認し、以下はそのままの記録を検査する。
& $p -B -X utf8 -m research.experiments.regression_summary archive $e "$d/check" "$d/summary.json" control curve joint
& $p -B -X utf8 -m research.experiments.regression_summary verify $e "$d/check" "$d/summary.json" control curve joint
~~~
