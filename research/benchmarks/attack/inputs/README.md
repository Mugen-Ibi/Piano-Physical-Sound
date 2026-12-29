# R41f　100万打点の相互入力

[事前計画](plan.md)・[生成、記録](trial.py)・[観測と置換](channel.cpp)・[再集計](report.py)。[R41c](../edges/README.md) で使った2つのコミットと、当時の両環境の集計が必要。異なる言語や音響回路の優劣を判定する実験ではない。

## 再現

Windows x64 と同じワークツリーを参照する WSL の Ubuntu x86-64。Python、Git、CMake、MSVC、GCC、Ninja。集計と検査には NumPy。リポジトリ直下で以下を実行する。Ubuntu の起動ラッパーはこの PC のワークツリーに移るために使う。別環境では同じ共有ツリーのルートで Linux 側コマンドを実行する。

~~~powershell
$p = 'artifacts/research-env/Scripts/python.exe'
$b = 'research/benchmarks/attack/inputs'
$case = 'another'
& $p -B -X utf8 "$b/test_inputs.py"
if ($LASTEXITCODE) {throw 'test'}
foreach ($mode in 'build','solve','feed') {
    & $p -B -X utf8 "$b/trial.py" $mode $case
    if ($LASTEXITCODE) {throw 'Windows side'}
    wsl.exe -d Ubuntu --exec sh artifacts/architecture/linux-env.sh env CMAKE_GENERATOR=Ninja python3 -B -X utf8 "$b/trial.py" $mode $case
    if ($LASTEXITCODE) {throw 'Ubuntu side'}
}
& $p -B -X utf8 "$b/report.py" $case
if ($LASTEXITCODE) {throw 'summary'}
& $p -B -X utf8 "$b/report.py" $case --verify
~~~

両側で build を終えてから solve、両側で solve を終えてから feed に進む。各処理は新しい出力先を作り、コード、生成された解法、実行物と入出力を照合する。同じ記録の再検査は最後の行だけ。保存場所は artifacts/rd07/fp41/inputs の試験名の下。2環境・2幅のストリームは計880 MB（ディスク上の十進表記、ビルドやログを除く）。

## ファイル形式

全系列は同じ順序。レートは44.1、48、88.2、96 kHz、各25万行。各レート内の生成分岐は行番号を16で割った余り。行番号は0始まり。ファイル名は発生元と SIMD 幅、親ディレクトリは実行環境と役割。以下はリトルエンディアンで1語4バイト。個別の入力と出力の照合には各段階の done.json を参照。

- generate は7語。原版 Contact の宣言通り、自由変位、初期変位、コンプライアンス、刻み、剛性、指数、速度係数を float32 で記録。
- solve は18語。元の2経路の float32 荷重、反復数と停滞数の整数、pow に渡した底7個と戻り値7個。反復数以後の欄は0。別の翻訳単位で第一反復展開版と原版、計測ありと通常の結果の全ビット一致を要求する。
- feed は6語。別環境の同一入力の pow の戻り値を使った解法の状態、呼出数、荷重の同じ値2語と反復数、停滞数。状態ビット1は相手より多くの呼出、2は底の不一致、4は回数差、8は結果の違い。底や呼出が異なった時点でその行の置換を停止し、残る呼出では自環境の関数を使う。不一致フラグを維持する。

report.json の表記で win-linux の左は入力生成、右は実行環境。solver_win は Windows 入力固定、generator_win は Windows 解法固定。差はすべて Linux 側から Windows 側を引く。interaction は両方を Linux にした件数から片側のみ切り替えた2件数を引き、両方とも Windows の件数を加えたもの。入力・力の差の分位点は線形補間。計測時間は診断用の入出力や検証も含む。
