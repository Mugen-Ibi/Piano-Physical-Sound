# R51b・c　再打の位相と初打の遅れを分ける

**一部の立上りが近づいたが包絡が悪化。聴覚的な改善は確認できず不採用。**
[R51a](../fast51/README.md) の弱い高音で後半の再励振が小さい問題も残る。試作の飛行開始を打鍵指令とする仮定は実機で未校正。現在の音源を維持する。

## [R51b](plan.md) 連打と他の演奏

既知の MAPS 開発用連打28録音を各2回。単位 dB、M1 全件の平均絶対誤差。補正を各版で推定した標準の比較。行と荷重の列は rows.json と [R51c](observation.md) の hits.txt の SHA-256 先頭部。

|方式|立上り|打撃間|帯域|包絡|初打|側方|高域|行|荷重|
|---|---:|---:|---:|---:|---:|---:|---:|---|---|
|control・null|7.689|3.612|5.866|3.756|3.704|3.395|7.780|10ac22d22e95ad|7c241a9662150b66|
|plane|7.673|3.621|5.865|3.773|3.704|3.401|7.765|4946cf3f78b35f|ed7b52aaea57dc39|
|relative|7.573|3.505|5.873|3.853|3.177|3.426|7.806|bcae9ecbec3999|56ef36aab2201365|
|short|7.671|3.604|5.860|3.814|3.554|3.398|7.772|295b87711079e6|5d713a596fc89aac|
|ballistic|7.592|3.476|5.857|3.831|3.177|3.414|7.786|fe554f355ed71c|d35f8c0eccd54901|
|repeat|7.604|3.662|5.858|3.794|3.704|3.415|7.774|4f22ce4dbb0c4d|dc77d755ffa2d5c6|
|coast|7.483|3.381|5.864|3.862|3.307|3.409|7.776|e0c1d0c9d0eb00|ea72f28ff32dc519|

- null は波形と観測値が現行と一致。2打目直前までの全28波形は現行と plane、現行と repeat、relative と ballistic の各対で一致。最後まででは各対で全て異なる。飛ぶ距離が同じなら初打は同じ。再打の差だけで初打の改善を説明できない。
- ballistic で5組の基準時刻が動いた。合成の時刻を現行のまま固定し、冒頭9秒の同じ高域通過処理から 0〜20 ms と20〜160 msの平均電力比を取り直すと初打は3.704→3.190。旗つき1件を除くと2.992→2.628（版ごとの推定なら2.614）。見かけの改善の全てを整列に帰せない。
- 他の374演奏でも現行と plane、relative と ballistic は各対内で一致。単音・短打・和音の順に初打は現行3.663・3.795・3.370、ballistic 3.606・3.684・3.259。包絡は4.105・3.483・3.266から4.190・3.517・3.286に全て悪化。全402行の識別子は順に control a8439b5eb2b2b135、plane b1947dcf016159e9、relative cb6dddc1b4c08a05、short 8d66aad33e48a567、ballistic 13b69111514d18c0、coast 1bcf4e9369107883。
- [R51d〜f](ears.md) の自然さは試作1、現行3、判断できる差なし20。近さは追加試験でも24回答全て差なし。個別の速い高音、ペダル中の揺れ、こもりの指摘を保存。精度を揃えた未使用個体との試験には進めない。

## R51c　物理的な結果と制限

通常の3,296対×8方式全てで初期貫通・正荷重なし・追跡未完・運動量差の規定超過は0。全試行のピークは現行132.55、ballistic 141.44、repeat 159.77 N。初打の正荷重まで現行0〜0.042、ballistic 0.188〜12.625 ms。後者の2打目は予測時刻から−1.125〜+0.833 ms。低音を中心に強打で28対、初期距離を弦の表面で制限。大振幅時に自由飛行開始位置の仮定が破れる。

全踏み、間隔一定で離鍵後5〜58 msを変えても、2打目と1打目の力積の比の範囲は0。間隔75〜350 msを変えた範囲は最大0.340。93番・速度15では比0.983〜1.002。打弦の時間が変わっても、弦が残っただけでは目立った弱化は起きなかった。無踏みで空白だけを変えた範囲は最大0.130。無踏みの変化には制音が含まれる。

別枠の極短間隔ストレスで2 ms後の次打が ballistic の初打を42/70で正荷重前に上書き。13 msは0/70、coast は13 msでも18/70。実演範囲の結果に加算しないが、遅延と指令の取りこぼしは実用上の問題。

## 再現

親3433956、[モデル](model.py) ddd15ee、[観測器](observe.py) 6cbc127。Windows MSVC Release、AVX2、48 kHz、既定パラメーター。原本 artifacts/rd07/r51/b1 と c1。新しい保存先を指定し、プロジェクトの研究用 Python から実行。原本がある場合はビルドを省き run に verify=True を付け、観測器の --build を外す。

~~~python
from pathlib import Path
from research.experiments.flight51.model import SUITE
from research.experiments.strike48.cohort import run
r = Path("artifacts/rd07/r51/b-replica")
x = r / "engines"
SUITE.build_all(x, 3, 2)
for n in SUITE.names:
    run(r/n, x, SUITE, n, repeat=True, workers=3)
    if n not in ("repeat", "null"):
        run(r/"dev"/n, x, SUITE, n, repeat=False, workers=3)
~~~

~~~powershell
python -B -m research.experiments.flight51.observe artifacts/rd07/r51/b-replica artifacts/rd07/r51/c-replica --build
~~~
