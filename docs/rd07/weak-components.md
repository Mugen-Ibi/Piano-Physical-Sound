# R44c・e　弱打の持続成分と初動、通常の製品試験

**curve は本体の強弱差を縮めるが、初動が実録に近づくかは開始点で変わる。joint は MAPS 高音で高域の強弱差を全16条件で悪化させた。** いずれも本体へ取り込まない。[R44b の判定](weak-response.md)も、[予備聴取](weak-listening.md)の識別結果も維持する。

[事前計画](weak-components-plan.md)・[修正済みの全集計](../../research/measurements/rd07/weak-components.json)・[独立検算と検出限界](../../research/experiments/velocity/detail_peer/README.md)・[製品試験の記録](../../research/measurements/rd07/weak-regression.json)。

## 開始点と初動

既知の全開グランド B1 の880打と MAPS の90打。control、edge、curve、joint の計3,880打の波形ハッシュを R44b と照合した。無シフトの shift は control と既存の出力が一致し、重複して合成しない。声部、ペダル、開始点、旧指標を追跡した。鍵別の強弱差について実録との絶対誤差を求め、鍵間の中央値が対照からどれだけ動いたかを示す。単位は dB。開始位置を変える検査では、実録と合成で一方だけ変えた場合、両側を変えた場合を含めて16条件を保持した。同じ素材を用いた測定なので独立試行には数えない。

|群・案|指標|固定|全16条件の最小 ～ 最大|警報条件数|
|---|---|---:|---:|---:|
|B1 全88鍵 curve|本体|−1.932|−2.052 ～ −1.568|0|
|MAPS 同ペダル20鍵 curve|本体|−0.115|−0.308 ～ −0.017|0|
|B1 高音33鍵 curve|初動|+0.228|−0.230 ～ +0.228|0|
|MAPS 高音8鍵 curve|初動|+0.119|−0.251 ～ +0.120|0|
|B1 全88鍵 joint|高域割合|−1.398|−1.508 ～ −0.909|0|
|MAPS 高音8鍵 joint|高域割合|+1.523|+0.214 ～ +1.528|16|

- 本体は初動後20～200 ms、初動は0～20 ms。B1 指令12の高音で、強打の基音付近に持続する電力を検出したのは1%基準で28/33鍵。このうち23鍵で振幅の固定点より20 ms以上遅い。その間の音量は検出後20 msに対し中央値 −8.48 dB。MAPS の弱打30鍵では MIDI の指令より20 ms以上早い固定点が4鍵。強打にも1鍵ある。背景、機構の予備動作、録音の編集・同期、基音自体の弱さを区別できない。
- 近傍ピークの強弱幅を比較できた共通集合は B1 の77/88鍵、MAPS の19/20鍵。curve での移動量の誤差変化は B1 で −0.003 cent 程度。部分音の重みや検出の影響があるため、調律精度の向上とは判断しない。

## 高域と持続線

弱打の2～16 kHzで、最初の20～200 msの全電力に対する各成分を計測し、後続2窓でも持続する線との比較を行った。以下の値は joint から実録を引いた鍵ごとの相対電力差の中央値。上表の強弱幅の誤差とは定義が異なる。

- B1 の指令12では、初窓の選択帯域を除いた残りが全88鍵で −14.85 dB。持続線が全系で検出できた64鍵に絞っても −16.13 dB。一方、高音の帯域全体は33鍵で +3.27 dB、持続線を検出できた20鍵に絞ると −1.70 dB に反転した。全体と検出可能な鍵を混同しない。
- MAPS で同じペダルの高音8鍵の持続線は +31.09 dB、当該打鍵から再探索した線は +22.26 dB、初窓の残差は +0.16 dB。単純な高域の一括調整では、持続成分と残差の違い、楽器間の方向差を説明できない。残差には急速に減衰した部分音、周波数変動、背景音も含まれ、機構雑音の測定値とは呼べない。
- 旧来の高域比と今回の成分別の帯域は窓や計算が異なる。弱打での差は最大 B1 2.056 dB、MAPS 0.031 dB。旧指標での採否を維持したまま、今後は弦・駒と機構ごとの信号、時間的な重なりを分けて検査する。

## 旧集計と閾値の訂正

独立検算で、初版 `summary.json` の補助警報 over が全音域の初動に +0.50 dB の範囲を使っていたと判明した。計画では高音初動だけが +0.50 dB、他は +0.10 dB。f717f63 で判定を修正し、閾値と同値・直上を分ける試験を追加した。初版の集計と同じ個票から再計算。10箇所で false が true になった。

- 対象はいずれも全鍵の初動で curve、joint の2案。B1 の q06/fixed と MAPS の fixed/midi、fixed/q06、fixed/q12、fixed/q24 で各1箇所。順は実録／合成。初動・本体・高域のすべての値と件数は不変。固定点同士の警報も不変。集計プログラムのハッシュと当該フラグを除いた全 JSON の同一性を照合した。
- `artifacts/rd07/weak-detail44/full1` の初版 summary と second は SHA-256 `b16556ffd8ea627eb26892db60e31aa9e9f61510b4e0aa320872cfed6d9c2211`。訂正版 fixed と fixed-2 は `6a801e9775e89eec153bb91aabc58ffecb2ecb3754538a6312ff49faf6682bef`。個票は `11c3329968a909d0888ea58e120739b999d2d4aa93ffe5c7bc781eb2a5d9cefa`。報告用の JSON は訂正版。旧版は保存し、当時の結果を消去しない。

## R44e 回帰試験

[計画と追試手順](weak-regression-plan.md)通り、Windows x64 Release、2並列、3433956 の CLI・アプリ・譜面・検査をそのまま使用。control、curve、joint で各24/24成功。元のテストでは弱打の実録との同等性が求められていない。計時や独立収録の検査の代わりにはならない。原本は `artifacts/rd07/weak-check44/first`。集計を再照合した。

## R44c 再現

~~~powershell
$p = 'artifacts/research-env/Scripts/python.exe'
$env:OPENBLAS_NUM_THREADS = $env:OMP_NUM_THREADS = '1'
$m = 'research.experiments.velocity.weak_detail'
$w = 'artifacts/rd07/weak44/full1'
$d = 'artifacts/rd07/weak-detail44/new'
& $p -B -X utf8 -m unittest "$m.test_detail"
& $p -B -X utf8 -m research.experiments.harmonics.selftest
& $p -B -X utf8 -m "$m.measure" $d $w --jobs 3
& $p -B -X utf8 -m "$m.report" $d $w "$d/fixed.json"
~~~

検査が失敗した場合は後続を実行しない。既存の個票だけで再集計する場合は full1 に対して measure に --verify を付け、report には未使用の別出力先を指定する。独立検算器は旧集計と個票の差を残すため full1 の初版を検査する。
