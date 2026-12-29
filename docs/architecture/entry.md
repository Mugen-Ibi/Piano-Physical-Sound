# A10i・k　初打前処理と受動弦の状態

**初打前の処理を描画入口で分けても、今回の通常版同士で公開出力は一致した。受動弦の内部速度にはゼロの符号差が残る。** この差が発音後の非ゼロのずれを生むという証拠はまだない。親が持つ分割依存はそのまま伝わる。速度と正しさを別に評価し、現行版は維持する。

[事前条件](entry-plan.md)・[公開出力の集計](../../research/measurements/architecture/a10i-entry.json)・[分割依存](../../research/measurements/architecture/a10i-causality.json)・[独立検算](../../research/benchmarks/receiver/audit10i/README.md)・[全レーンの実測](../../research/experiments/receiver/lanes/README.md)・[その集計](../../research/measurements/architecture/a10k-lanes.json)

## 公開 API と分割依存

Windows x64、3433956 の隔離ビルド i1、2幅。初打前処理を省略する entry は base と、位相を保持する entry36 は direct36 と比較した。両組とも設定を個別に変えられる lab のインスタンス4個を加え、各264条件を2配置で照合した。正のゼロだけを省く zero は一切省かない off と264条件で照合。全比較で PCM、公開状態と設定に差0。

- 初打前やペダルを含む丸め・FTZ・DAZ の遷移は各512履歴、4,096呼出し、526,848フレームで差0。lab を含むがこの遷移での lab は有効側のみ。通常の264条件は全生波形を保存していない。独立検算では6版の通常経路で各18回、108対を追加確認。
- [先行差の再現](receiver-causality.md)で、後続のペダル動作が分割より前の出力に影響したのは base・entry が各16/64、direct36・entry36・zero・off が各0/64。受動弦の単独試験の先行差は base が432/1,152、direct36・zero・off が各0/1,152。zero と off はこの記録で一致。
- 単独記録の最終座標は指定鍵の第1部分音に限られ、他の部分音は網羅しない。direct36 と off では先行差がなくても出力は異なる。微小状態を消す条件を変更する際は、構造だけの移行とは別に扱う。

## 見落とした状態を読んだ結果

独立検算が予想した第8部分音を含め、A10k では各音源を同一ソースから別途組み、弦88鍵×8部分音の変位と速度、ダンパー、負荷フィルター、該当する位相を読んだ。無入力またはペダルの後で最初の打鍵直前に差があったのは base / entry と direct36 / entry36 で各804/1,360、off / zero で262/1,360。すべてゼロの符号。44.1 kHz、ペダル全開1,024標本、閉鎖8,192標本から他鍵を打つと、entry 系の両組で MIDI 88 の第8部分音の速度に73標本後も −0 / +0 が残った。同じ幅の対で非ゼロと位相の差は観測しなかった。内部状態の全ビット一致を根拠に採用できない。

## 再検算

既存の i1 では次の verify を使う。新規ビルド時は別名で models、proof record、proof verify、causality isolated、causality public、causality replay、causality verify の順。各段階が失敗したら先へ進めない。A10k の追試は上の全レーンの実測を参照。

~~~powershell
$p = 'artifacts/research-env/Scripts/python.exe'
$d = 'artifacts/architecture/entry/i1'
$m = 'research.experiments.receiver.entry'
& $p -B -X utf8 -m "$m.proof" verify $d
& $p -B -X utf8 -m "$m.causality" verify $d
& $p -B -X utf8 research/benchmarks/receiver/audit10i/check.py
~~~

[A10j の計時](entry-timing-plan.md)では事前審査を受け、j1 の浮動小数点の閾値比較を ea445b0 で整数と有理数に置き換えた。5% と10%ちょうどを超過に数えない。計画値は変更せず、実測前に作成した j2 で比較する。
