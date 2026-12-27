# R53f　和音の退行がどこに残るか

**自己負荷の再検討を優先する。** [事前計画と介入](plan.md) 17e30cb。親 3433956、比較 [R53c](../bridge53/README.md) 889107f。現行に対する和音の包絡誤差の増分は wire で+0.274 dB、各鍵の板を独立にしても+0.246 dB残った。別の鍵への伝播が和音の退行の主因という説明を弱める。ただし個別和音への影響は小さくない。

|板の扱い|初動|包絡|スペクトル|別鍵への結合だけを切った時のPCM変化 /194|
|---|---:|---:|---:|---:|
|現行|3.3701|3.2664|5.0934|対象外|
|wire|3.2915|3.5408|5.2909|—|
|wireSelf|3.2934|3.5127|5.2908|175|
|quarter|3.3474|3.2873|5.1112|—|
|quarterSelf|3.3479|3.2916|5.1128|175|
|lightUnload|3.2383|3.3983|5.1398|対象外|
|shift92|3.3689|3.2777|5.0952|対象外|

- 全194和音のM1平均絶対誤差、単位dB。普通単音90、短打90、同音連打28は元の共有板と対応する独立板で各208演奏の全行が同一。独立化で発音基準・警告は全402件不変。制音や放射を含む部分を全て独立化したわけではない。
- 強い結合を切ると175件中、包絡は98件で近づき77件で離れる。変化量の絶対値平均は初動0.0620、包絡0.0840、スペクトル0.0351 dB。包絡は P5_M36-95_I60-68_S0_n14 で−0.808、P4_M21-108_I60-68_S1_n11 で+0.751。quarter は同じ175件で0.0110、0.0163、0.0060 dB。包絡はP4_M36-95_I60-68_S0_n42で+0.580 dB。
- lightUnload は単音包絡4.2197（現行4.1046、quarter 4.0468）。損失を減らすだけで和音初動は近づき、包絡は悪化。連打包絡3.7491は quarter 3.7495に近い。対応する疎結合の利得を連打包絡からは確定できない。
- other の96モードを92に戻した shift92 はPCMが340件変化。しかし単音包絡4.1511、和音包絡3.2777は元と小数4桁で一致。変化した188和音で包絡誤差の変化幅は0.003 dB未満。R53cの単音包絡が0.97倍で逆転した理由を、モード数だけの変化では説明できない。
- 波形の差は可聴性を意味しない。R53d・eと独立した聴覚比較はここでは未実施。各鍵の独立板は診断専用。どの案も採用しない。駒の移動度、減衰と音程、ハンマーの圧縮に対する書戻しの影響は別の課題。

## 再計算

R53cのPython例で `research.experiments.isolated53.model` と新規出力先を指定。元の実行は `artifacts/rd07/r53/f1`。同一条件で5案、連打は各2回照合後、開発402件で再照合。devのrows.jsonのSHA-256先頭は control a8439b5eb2b2、wireSelf b0beba05cba4、quarterSelf 45fc8a5cea9a、lightUnload a76333053fa0、shift92 34a007e02e6e。Windows x64 / 48 kHz / AVX2 / 既定。元の c1 から同一行・同一入力で比較。

```python
for a, b in (("wireSelf", "wire"), ("quarterSelf", "quarter"), ("shift92", "other")):
    rows = h.read(r/"dev"/a/"rows.json")
    old = h.read(r.parent/"c1"/"dev"/b/"rows.json")
    pairs = list(zip(rows, old, strict=True))
    assert all(x["id"] == y["id"] for x,y in pairs)
    if a.endswith("Self"):
        assert all(x == y or x["style"].startswith("P") for x,y in pairs)
    changes = [(x,y) for x,y in pairs if x["style"].startswith("P") and x["synth"] != y["synth"]]
    for k in ("attack", "envelope_mae", "spectrum_mae"):
        delta = [abs(x["delta"][k]) - abs(y["delta"][k]) for x,y in changes]
        print(a, k, len(delta), sum(map(abs, delta))/len(delta), min(delta), max(delta))
```
