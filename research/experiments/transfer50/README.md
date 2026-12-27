# R50b　ハンマーの初速と鍵の戻りを同時に変える

**一部の条件で改善したが、別の条件で悪化した。** [聴取](ears.md)で切れ際の低い音は知覚されたが、自然さと近さの両方を改善できなかった。打弦と反力の単純な組合せは採用しない。R45f の soft 単独の聴感はまだ不明。[原因を分けた追試](../isolate50/README.md)。

## 同じ録音での変化

[計画](plan.md) d8c356f、親3433956。無踏み弱打の離鍵付近の差を [R50a](../return50/README.md)と同じ方法で比較。最初の2打の絶対誤差の平均、dB。各鍵で左から保持音に対する低域の山、低域内の上昇、等音量で聴いた区間の離鍵後低域。

|条件|54 v32|69 v8|
|---|---|---|
|現行|4.46 / 6.64 / 3.29|11.24 / 13.90 / 5.295|
|soft|4.46 / 6.64 / 3.29|11.88 / 13.79 / 5.93|
|softDrop|0.40 / 2.56 / 0.795|2.11 / 0.71 / 7.67|
|softHalf|0.60 / 2.19 / 0.195|7.18 / 3.89 / 11.71|
|map2|5.44 / 8.28 / 4.40|16.07 / 12.94 / 10.17|
|map2Drop|4.27 / 7.11 / 3.26|9.05 / 5.94 / 3.34|
|map2Half|4.01 / 6.88 / 3.33|4.87 / 2.31 / 0.76|
|map2Key|1.76 / 4.68 / 1.39|1.83 / 3.16 / 5.99|
|map3|5.25 / 5.18 / 4.18|15.02 / 13.19 / 9.11|
|map3Drop|3.24 / 3.19 / 2.18|6.07 / 4.28 / 0.91|
|map3Half|2.91 / 2.60 / 2.44|1.77 / 0.41 / 3.395|

map3Half でも聴取窓の低域が最大になる時刻の誤差は54で85 msのまま、69では10 → 27.5 ms。69の90〜110 Hz、170〜219 Hzの平均差は −13.15、−26.93 → −0.28、−1.09 dB。63の弱打・踏み込みは30〜125 Hzがなお +8.44 dB。連打全28件の M1 再上昇誤差 7.689 → 7.874 dB、打撃の相対差 3.612 → 3.643 dB。

開発の402演奏（通常90・短打90・連打28・和音194）の M1、注意付きも含む。dB。行ごとに条件が同一の比較。分割と方法は [R48a](../strike48/cohort.md) を維持。列の指標だけで判定しない。

|案|通常 スペクトル / 包絡|短打 スペクトル / 包絡|連打 スペクトル / 包絡|和音 スペクトル / 出だし|
|---|---|---|---|---|
|現行|6.659 / 4.105|6.649 / 3.483|5.866 / 3.756|5.093 / 3.370|
|soft|6.522 / 4.103|6.617 / 3.476|5.804 / 3.759|5.083 / 3.368|
|map2|6.180 / 4.517|6.898 / 3.543|5.723 / 3.868|4.870 / 4.113|
|map3|6.278 / 4.396|6.772 / 3.510|5.752 / 3.825|4.877 / 4.019|
|map3Half|6.248 / 4.337|6.745 / 3.494|5.726 / 3.839|4.877 / 4.019|

## 強弱の変化

別に同じエンジンの打弦変更のみで開発 B1 の880打鍵（88対）、MAPS NO の90打鍵（ペダルが同じ20対）を再測定。後者は402演奏と重複。従来の発音時刻を固定した強弱幅の絶対誤差中央値。左から胴部、明るさ、アタック、dB。[従来の警報](../velocity/recorded_panel.py)は両時刻基準・音域を含むので件数は独立した失敗数ではない。

|案|B1|MAPS|警報数|
|---|---|---|---|
|現行|11.144 / 12.353 / 9.853|10.637 / 7.631 / 12.697|0|
|soft|9.051 / 12.401 / 9.555|10.522 / 7.515 / 11.867|0|
|map2|4.804 / 9.124 / 8.052|5.324 / 3.694 / 6.493|6|
|map3|4.965 / 11.178 / 9.142|5.172 / 5.217 / 8.057|2|

全音域では良くても、高音の B1 アタックは map2 で12.576、map3 で10.450 dB悪化。新たに検出した発音時刻でも同方向。全970件で波形ピークは1未満。独立監査では高音33鍵中31鍵でこの悪化を確認し、実録の発音点が強打で移動することも指摘。検出器の影響と音源の問題を分離する必要がある。音域別の再補正は見送る。

## 再現

Windows x64、MSVC 19.52 Release、48 kHz AVX2、Python 3.13.14、NumPy 2.4.6、SciPy 1.17.1、OpenBLAS と OMP 各1。操作順固定、エンジン既定の乱数のみ。artifacts/rd07/r50/b1 配下。全308件を繰り返し照合。追加の5案×402件も RE 部分は全項目一致。全演奏の rows.json SHA-256の先頭16桁は表順に a8439b5eb2b2b135、5f8022a12a4b1b99、d8a39c46f20f30da、f44f85e1006ae012、637bf3a630e38206。各版別の開始、終了、入力・出力・採点は start、done、rows に残した。returns-v2.json は e3cf701b90284470ef4d67a06a592600aff3b6ec727ef0769a5cf3deec408924、audio/rows.jsonl は f15aad0582a73370a80349f60204dd9cc6679c2d6e2551b08e446b1b58aac56e。

~~~python
from pathlib import Path
from research.experiments.return50 import probe
from research.experiments.strike48 import cohort as h
from research.experiments.transfer50.model import SUITE as q
from research.experiments.transfer50.model import PANEL as reduced
from research.experiments.velocity import recorded_panel as panel
import json
from research.framework import provenance as prov
saved=Path('artifacts/rd07/compliance45/f1/audio/rows.jsonl')
assert prov.digest(saved)=='ac770238faa0bc8367e44dc71381912514320485f012e19fe60605a08ce1bae0'
old={(a["id"],a["set"]):a["curve-noL"]["pcm"] for raw in saved.read_bytes().splitlines() if (a:=json.loads(raw))}
assert len(old)==970
def check(row,original):
 assert row["soft"]["pcm"]==old[row['id'],row['set']]
 if row["v"] in (1,127):
  assert row["control"]["pcm"]==row["map2"]["pcm"]==row["map3"]["pcm"]

r = Path("artifacts/rd07/r50/replay-b")
x = r / "engines"
q.build_all(x, 3, 2)
for verify in (False, True):
    for name in q.names:
        h.run(r / name, x, q, name, repeat=True, verify=verify)
probe.run(r, q.names)
for name in (*reduced.names, "map3Half"):
    rows = h.run(r / "dev" / name, x, q, name)
    assert [u for u in rows if u["style"] == "RE"] == h.read(r / name / "rows.json")
panel.record(r, reduced, check, 3)
rows,_,end=panel.replay(r,reduced,check)
spans=panel.dynamics_panel(rows,reduced.names)
print(panel.metrics.FIELDS)
def fmt(x):return ' '.join('%.3f'%v for v in x[:5])
for n in reduced.names:
 c=panel.checks(rows,n)
 print(n, c['changed'], c['over'], c['max'],c['shifts'],c['shift_ms'], 'alerts',len(panel.alerts(spans,n)))
 for clock in ("common","own"):
  for s in ('b1','maps'):
   z=spans[clock][s]["all"][n]["error"]
   print(clock,s,fmt(z['median']), 'd',fmt(z['delta']))
 for k in panel.alerts(spans,n)[:4]: print(k)
~~~
