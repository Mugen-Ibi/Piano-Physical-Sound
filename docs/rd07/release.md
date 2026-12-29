# R37　離鍵の音を初打から分ける

**現行の離鍵音や打鍵曲線を一律に変える案は保留した。** MAPS 近接の開発群だけで、通常打鍵90、短打90、連打28の計208件を追った。R37d では同じ通常打鍵90件と、既知の B1 グランド880件を用いた。対象楽器は各1台。判定は数値比較であり、聴感の確認は別に必要である。

|試験|測定と結果|次の仮説|
|---|---|---|
|[a 余韻](../../research/experiments/release/README.md)|無踏みで鍵89未満の連打は、離鍵後160〜240 msで合成が2.77 dB過大。終端800〜880 msで実録の背景より10 dB以上強い7件に絞ると9.04 dB過小。中央値。|時間や残り方の異なる成分を分離して測る。マイクの暗騒音と共鳴も分ける。|
|[b 鍵盤の行程](../../research/experiments/key_return/README.md)|鍵72以上の通常打鍵10組の弱強差で、復帰を押し込みの仕事に応じて変えると低域のピークの誤差は17.10→2.61 dB。初打を基準にした相対差の誤差は8.55→13.25 dB。|初打そのものの音量幅が約10 dB広い。離鍵の時刻合わせで判定も変わる。|
|[c 発生経路](../../research/experiments/release_paths/results.md)|高音の通常打鍵と連打序盤では着地が強い。短打には打撃・ペダルなどの残りも効く。元波形と成分との内積では打消しによる負の寄与もある。|切り離した成分の電力を足し合わせると誤る。|
|[d 初打](../../research/experiments/velocity/results.md)|B1で指令と初速を比例させると強弱の音量差と高域割合差が両方改善した鍵は、低中音49/55、高音1/33。中音の弱打は高域が依然不足。|打鍵機構とフェルトの圧縮を分けて検証する。B1 には背景の推定に必要な打鍵前の長さがない。|

表中の値は各報告内で指定した範囲でのみ比較する。初打の分析時間幅、ピークの意味、背景の基準は共通でない。離鍵後が同じ時間でも、連打の初期と最後は別の打撃と履歴を含む。

## 移植した測定処理

[共通処理](../../research/experiments/release/common.py) は対象ファイル名の全件確認、開発分割の制限、MIDIの鍵数とペダルの照合、20 Hz 高域通過、初打時刻の推定を担当する。元の a は110〜320 ms、b と c は110〜210 msを背景に使う。d は別の窓丸めと B1 の最大値からの起点を持つため独立の時刻推定を残した。出力音声や楽曲を製品に持ち込まない。元の診断には無効化できないよう `python -O` を拒否する処理を加えた。

各フォルダー内の計画、元の集計、元のバイナリや計測時のスクリプトを識別する値を保持した。移植前と移植後のファイルの対応は[再実行時の照合結果](../../research/measurements/rd07/release-port-full.json)にある。[照合器](../../research/experiments/release/verify.py) では a〜c の各208件と d の970件の個票ファイルの全バイトから SHA-256 を計算して比較し、集計値を照合した。識別情報の差は集計値の比較からのみ外した。b は最初の再実行で json の import が足りず中断。修正後に別の場所で再ビルドして計算した。

リポジトリ直下で上表の a・b、[c](../../research/experiments/release_paths/README.md)、[d](../../research/experiments/velocity/README.md) の再現手順を実行する。出力先は未使用のものに変更する。照合の例は次のとおり。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
& $py -B -m research.experiments.release.verify artifacts/rd07/release37/replica artifacts/rd07/return37/repeat2 artifacts/rd07/paths37/repeat artifacts/rd07/dynamic37/repeat artifacts/rd07/release-recheck.json
~~~

R32 と旧06の測定、[開発用MAPSの制限](maps.md)、[B1の制限](bivib.md)、[R28での入力曲線の逆転](command-law.md)を参照。未使用のアップライト B2 や MAPS の予備群は対象外。
