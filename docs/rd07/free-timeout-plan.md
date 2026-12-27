# R38m　自由振動を分離した解析と従来の回帰検査

2026-12-27 03:42 UTC。L1・V1・V3 の CTest と単独解析の前に定める。[R38k の一致範囲](precision-tail.md)を越える実用上の退行を検出する。R38h/j の結果、旧 hammer の判定、音響品質の基準は維持する。

- R38k の full2 の3案で、元のコミットから CMake、アプリケーション、譜面、検査と旧監査を取り出し Windows x64 Release で無変更の CTest 24件を各1回実行する。並行度2。成績を記録し、失敗しても消去やすり替えをしない。試験中には他の測定があり得るので所要時間の比較には使わない。R38h の対照は保存した実行物と全24件の結果を再使用する。試験入力の一致とコマンドの差を別々に記録する。
- [R38j](timeout-plan.md) で解析を完了できなかった D1・D3 と同じ物理条件を持つ L1・V1・V3 について、時間切れの有無を改めて調べる。CTest の結果によらず、R38h の対照、L1、V1、V3 の固定順で各1回だけ。元の試験と同一の実行ファイル、作業場所、譜面、解析コマンド、150秒制限、R38j のサブプロセス関数を用いる。他の実験・取得・ビルドを停止し、電源設定と CPU の割当は変更しない。途中経過に基づく停止や再実行を行わない。各回の直前に実行物を照合する。
- 各実行で経過時間、終了状態、出力サイズ・ハッシュ、正常終了時の解析値と信号検査を保存する。成功例では音符数とフレーム数の一致も確認する。対照は前回の実行物と出力も照合し、差があれば記録する。150秒で打ち切った場合の最終所要時間は不明とする。1回の完了から速度比、音響同一性、長時間稼働の可否を判断しない。過去に失敗した回帰検査の代用にはしない。
- 回帰検査の取得と検証には他系列でも利用可能な共通の集計器を使う。R38h/j の原スクリプトは古い証拠を再現するために凍結したまま参照する。

## 再現

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$r = 'artifacts/rd07'
$check = "$r/free-check38/check"
$m = 'research.experiments.coupled.free.timeout'
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = $env:PYTHONDONTWRITEBYTECODE = '1'
& $py -X utf8 -B -m research.framework.regression "$r/free38/full2/engines" $check L1 V1 V3 --jobs 2
# 非ゼロのときは24件の記録の有無と失敗内容を確認する。
& $py -X utf8 -B -m $m check $r "$r/free-check38/first"
# 上記を確認し、他の実験を止めて新規名で1度だけ計時する。
& $py -X utf8 -B -m $m run $r "$r/free-check38/first" --exclusive
& $py -X utf8 -B -m $m verify $r "$r/free-check38/first"
~~~

実測後は同じ計測先で verify のみを行う。R38h/j の保存済みの原本、full2、初期のエンジンと検査結果が必要になる。
