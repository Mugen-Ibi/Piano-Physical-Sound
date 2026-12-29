# R42　同じ音量幅での初動と音色

[実験計画](../../../../docs/rd07/iso-response-plan.md)に沿った開発資料での診断。現行音源の指令対レベルの測定値を逆引きする。元の録音に合わせた初速や音域別の係数表を製品に追加する工程はない。

## 入力と実行

Windows x64、AVX2、MSVC Release。R31p 3433956 の Git オブジェクト、[R37d](../README.md) の既知の資料、移植後の同じ全個票、[研究用 Python](../../../../docs/architecture/research.md) が必要。MAPS 0.5 ENSTDkCl（Emiya、Badeau、David）開発 NO90件、BiVib 0.9.1（Papetti、Avanzini、Fontana、CC BY-NC-SA 4.0）蓋全開グランド880件。R37d と同じ非商用研究で、個票・元録音・推定した対応表はローカルに置く。新規参照の発掘は行わない。毎回未使用の実験先を使い、失敗したらその後のコマンドは実行しない。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:MKL_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$root = 'artifacts/rd07/response42/new'
$prior = 'artifacts/rd07/dynamic37/shared-1'
$m = 'research.experiments.velocity.response'
& $py -B -X utf8 -m unittest discover -s research/tests -p response_analysis.py
& $py -B -X utf8 -m "$m.probe" "$root/engines" --jobs 2
& $py -B -X utf8 -m "$m.study" $root $prior --jobs 3
& $py -B -X utf8 -m "$m.report" $root $prior "$root/summary.json"
~~~

[初速の制御](probe.py)はスレッドごとに独立する実験 DLL。生のキーイベント1回に対して指令値と速度表を参照する値を別々に設定し、速度、圧密の指標、硬さ、伝達を読み出す。[本体](study.py)は原本と無変更設定、近傍への実際の指令置換と同じ設定の観測用 DLL の全PCMハッシュの一致を求める。970件すべてで開始点を含め R37d と照合する。圧密に依存した初速の変更はシフトなしでは発生しないことも照合。CLI の書出し経路や製品のSDKには観測用の関数を追加しない。

## 読み方

- [推定](curves.py)の train は訓練鍵、knots は丸め前の変換値、low と high は端点に丸める前の範囲外の件数、ties は1～127の隣接する変換結果が同じ整数となる回数。鍵数に対して集約するので、複数鍵が同じ表を使う場合には繰り返しを含む。B1 内では11鍵単位で除外する。self は対象鍵自身で求めた結果であり、未使用の資料への性能には含めない。
- [集計](report.py)の並びは各楽器内の models、各数値は fields を参照。changes は実録を先頭に加えた強−弱の中央値、signed と absolute は差の符号付きと絶対値の中央値。level は20～200 msのレベル、bright は2 kHz以上の電力割合、center は重心の対数（oct）、attack は初めの20 msと本体の相対レベル、strike は同じ初動のレベル、decay は220～400 msと本体の相対レベル。alt、altBright は開始点を再検出した場合。他の音量と組成の値の単位は dB。ピッチの一致を評価しない。
- interaction は同一組の「両方−初速のみ−他のみ＋無変更」を計算した後の中央値。interaction_abs は組ごとの絶対値の中央値。両方で正の増減があっても、効果が加算的ならこの値は0になる。closer・worse は個々の絶対誤差が基準より小さい・大きい件数を表す。level と bright の両方が近づいた件数は both。
- command は指令だけ、speed は速度だけを変更した条件。near は両方を近傍からの値に変更。global はB1の鍵をさらに広く使う。B1 では強弱間の音量逆転と変換値自体の同点を区別する。変換値が同じでも個別の基準開始時刻の差で計算窓がずれ、レベルが完全にはそろわないことがある。

個別のハッシュは render/rows.jsonl、計測の出典は start.json、個票確認は finish.json。集計だけを再実行する場合は最後のコマンドの出力名を変え、再生成物の全バイトを照合する。
