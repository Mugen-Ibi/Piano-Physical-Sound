# R37c　離鍵付近で低音を作る経路

[開発208件の結果](results.md)・[計画と誤差上限](plan.md)・[隔離ビルド](models.py)・[計測](study.py)・[集計](summary.py)。標準エンジンの切替機能の追加はない。[主集計](summary.json) と [追加診断](diagnostics.json) を同梱。追加診断は事前の判定基準には用いていない。

リポジトリ直下、MAPS開発データと out/rd07/mapsdevr32 がある環境。移動時は $pack を指定し直す。$work は新規の管理外作業先。

~~~powershell
$pack = 'research/experiments/release_paths'
$work = 'artifacts/rd07/paths37/repeat'
$py = 'artifacts/research-env/Scripts/python.exe'
& $py -B "$pack/models.py" $work
& $py -B "$pack/study.py" $work
& $py -B "$pack/summary.py" $work
& $py -B "$pack/diagnostics.py" $work
~~~

隔離コピーで0は通常出力、1は出力保護前、2〜7は発音弦、受動弦、ダンパー落下、落下を除く機構全体、さらに着地を止めた機構、さらに即時離鍵を止めた機構。8〜10は室内を止め、plate、boardの順でさらに止める。音源軸の検算は2+3+4+(5−6)+(6−7)+7と1の独立な出力の比較。伝達軸は差の定義が望遠和なので閉合は実装と丸めの検査に限る。着地と即時離鍵の分離も差分であり互いの独立性を証明しない。

集計の配列順は axes。median は各経路の符号付き寄与、単独電力比、除去時の同窓変化dB。各列の中央値なので和は1にならない。wins は最大寄与件数、negative は−0.01未満件数、closure は各例での寄与合計と1との差の最大値。fixed と new は各経路を取り除いてピークを取り直した場合の初打相対誤差絶対値の中央値で、前者は初打を固定、後者は初打からも取り除いた値。observed は保護後、prelimit は保護前、clear は明瞭な実録に対する保護後で、件数・符号付き差中央値・絶対誤差中央値・正差件数。early は全域での初打構成のみ。PF は初打差・低域ピーク差・初打相対差の順、各経路名はその経路を除去した値、出力の中央値と対ごとの誤差絶対値の中央値。個票、ビルドと資料は持ち出さない。
