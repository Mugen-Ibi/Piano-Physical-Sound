# R50c・d　離鍵と打弦を変えて聴こえたこと

**一部の条件で改善したが、別の条件で悪化した。** 69P の弱打が切れる際、2セッションとも試作側の低音に気づいた。片方は自然な離鍵と感じ、もう片方は音が目立つため現行を選んだ。実録に近いかを尋ねた別の2セッションでも評価が割れた。全体に自然になったとは判断しない。

[提示前の設計](listen.md) c97387c、[R50b](plan.md) の control と map3Half。全て既知の MAPS 開発群。初めの6件と高速部の6件で別の録音を使用し、方式間・逆順の組で再使用。重複を除いて12録音、10鍵、1台。GPT 6.3 Astra の4セッション全てで直接音声の受信を報告、事前6/6、混合対照2/2。対ごとに回答を固定した後で採点。欠測なし。

|問い|試作 / 現行 / 差なし|両順で試作 / 現行 / 差なし|A / B|試作と現行の選択割合の差、鍵の再抽出による95%範囲|
|---|---|---|---|---|
|[自然さ](../../measurements/rd07/transfer50-b.jsonl) j29・30|1 / 3 / 20|0 / 1 / 10|1 / 3|−8.3ポイント、−23.1〜0.0|
|[実録への近さ](../../measurements/rd07/transfer50-c.jsonl) j31・32|6 / 2 / 16|1 / 0 / 7|2 / 6|+16.7ポイント、0.0〜35.7|

- 54P と69P の無踏みで実録への近さは両方とも後半 B を選び、対応する版は逆転。54の自然さは両順とも差なし。低域を強くすると間違いなく良くなるという予測は支持されない。
- 63P 踏み込みだけは両順とも自然さは現行、実録への近さは試作。どちらにも打撃間の響きへの言及がある。質問の差と評価者の差は分離できない。
- 93P 無踏みの終盤は全問で差なし。実録に比べ両方の高音が強く、中盤以降も打撃が明瞭なままとの指摘。36M 踏み込みの終盤は最後の急な変化、45F 無踏みは硬い響きへの言及。音量の推移、打弦の残響と時刻を分けて追加調査。
- [鍵単位の再抽出](../listening/votes.py)は記述のみ。各鍵に両順と該当演奏を含め20,000回、種4907。選んだ鍵の構成への感度であり、母集団の信頼区間や識別率の同等性は推定しない。自然さと似ていることの回答を合算しない。

## 追跡

元の入力は artifacts/rd07/r50/b1、出力は artifacts/rd07/ears48 配下。Bに [TAKE](../listening/TAKE.md)、Cに [LONG](../listening/LONG.md)。次のコマンドの出力先は空の新規ディレクトリ名にする。sealed.json の時刻は再現対象外で、刺激のハッシュで照合する。原音と対応表はローカルにのみ保管。

~~~powershell
& $py -B -X utf8 -m research.experiments.transfer50.listen B artifacts/rd07/r50/b1 artifacts/rd07/ears48/replay50b --seed 162584178428078294765083263540731944401
& $py -B -X utf8 -m research.experiments.transfer50.listen C artifacts/rd07/r50/b1 artifacts/rd07/ears48/replay50c --seed 62003292381133497195406881559378018423
& $py -B -X utf8 -m research.experiments.listening.votes research/measurements/rd07/transfer50-b.jsonl research/measurements/rd07/transfer50-c.jsonl
~~~

|方式|保存先|提示の封印 SHA-256|回答の固定 SHA-256|
|---|---|---|---|
|B|c50|4ab5d63d0867977070fdee48c461ad0a83647b1c46c9885b5de69f4abf57a050|68bd5a59652761d199e4640cdbea8d93c3a102afc57a404be8eba547dc9ce8d8|
|C|d50|7f0fbd35ab181909fc8c72cdef9d1459693c8bc6b5c87353c097449275ba38d9|07781681866966fac53fb5b760ac081c1f986831f18892cc0bbcb8fb9308f826|
