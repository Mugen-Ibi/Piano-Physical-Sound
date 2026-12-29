# R38e/f　計算式と保存精度、荷重、再打鍵

[単発の事前計画](../../../../docs/rd07/precision-plan.md)・[再打の事前計画](../../../../docs/rd07/precision-return-plan.md)・[比較元](../instrument/README.md)。現行の弦方式から分岐した研究用コピー。接触力の主経路だけを比較する。室内、響板、機構、受動弦からの帰還を新たに入れた実験ではない。

## 状態と演算

- [variants.py](variants.py) が Git の3433956からエンジンを切り出す。各実行に対する差分は model.patch。A1、A3 の材料とシフトの扱いは [R38c](../instrument/variants.py) に合わせる。
- [rotation.inc](rotation.inc) はモードへの入力と出力、自由応答と荷重1 N当たりの応答を保持する。[mechanics.inc](mechanics.inc) で接触の前に係数を準備し、タイムステップでは自由変位と応答を加算して、フェルトとハンマーの連立を1変数にする。状態と係数は各鍵が固定配列で所有する。D と F は自由時も倍精度の状態を進める。M と H は接触探索を終えた後、最初の自由ステップから元の単精度 SIMD の弦で進める。
- [advance.inc](advance.inc) と [secondary.inc](secondary.inc) で実際の荷重を作用させる。倍精度の機械状態を使っている間も、読み出しと退避用に同一刻みの単精度の値を用意する。M では各時刻で弦の状態そのものを丸めてから測定する。休止とリセットで過去の精密状態の使用を止め、再打の際は現在有効な状態を選ぶ。打弦指令は陽に与え、機械的に不可能な入力を抑制していない。
- [observer.py](observer.py) は R38c の独立したモード質量・打点の再構成を活用し、記録対象を実際の機械状態へ変更する。単精度の読み出しも照合し、状態が切り替わる前の時刻で丸めによる変化を別に測る。[観測用の共通ビルド](../../../framework/observation.py)により測定用 API、計時、ディスク入出力の依存性は製品から分離する。R38c の計測器と旧規約のハッシュは変更しない。
- [repeat.py](repeat.py) では同じ観測器を用い、[後打の手順](repeat.inc)で Bank の実際の処理を進める。前打の支持高さを変更し、後打は各ステップを観測する。後打は重みが変わるため、打点の初期化の前後で同じであるべき量は弦の状態とエネルギーである。ハンマーの位置は新しい打点に整合させる。

## 再現

Windows x64、Git、CMake、C++20、[研究環境](../../../../docs/architecture/research.md)。未使用の出力先を選び、各段階で成功を確認してから次へ進む。R38a の dynamic と R38c の full1 は再現したフォルダーも指定できる。どちらも保存済みの識別、測定器、入力、出力の照合を行う。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:MKL_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$d = 'artifacts/rd07/r38e/replay'
$m = 'research.experiments.coupled.precision'
& $py -X utf8 -B -m unittest discover -s research/tests -p coupled_precision_analysis.py
& $py -B -m "$m.variants" "$d/engines" --jobs 2 --parallel 2
& $py -B -m "$m.capture" "$d/engines" "$d/probes" --jobs 2 --parallel 2
& $py -B -m "$m.analysis" $d artifacts/rd07/r38/full1 artifacts/rd07/r38/dynamic "$d/audit.json"
~~~

[analysis.py](analysis.py) で単発の全条件、レート別、元の試験に対する増減と荷重列を照合する。D と H は両者の接触が一致するはずなので、各幅で全単発の荷重列のバイト一致を確認。補助診断を通過後、次を実行できる。

~~~powershell
& $py -B -m "$m.blocks" $d "$d/blocks.json"
& $py -B -m "$m.repeat" $d --jobs 2 --parallel 2
& $py -B -m "$m.replay" $d "$d/repeat.json"
~~~

[replay.py](replay.py) は1188本の荷重列と行の対応を照合する。条件順は key、v1、s1、vel、soft、ms、rail。s1 と soft はソフトペダルの正規化量。rail は支持高さを100倍した値。旧ハンマーがまだ追跡中なら直前の力、運動・内部エネルギーも記録する。strata の各値は条件数と、その中の違反条件数。max_at の末尾は最大値を取ったステップで、ステップを持たない量では null。H のみを分母とする追加の仕事誤差と、S+H を分母にする主判定を区別する。

数値計算の観測中は速度、発音負荷、音質の向上を判定しない。手元のデータを消して作り直す必要はない。作業先を変えれば同じソースから複数回生成できる。
