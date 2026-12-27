# R49　上音のうなりと実録への近さ

**一部の条件で改善、別の条件で悪化。どの試作も採用を見送る。** [R48b](../strike48/README.md)で注目したペダル保持時の上音。近接峰を作れても、同じ次数での再現が他の録音に広がらない。[独立聴取の計画](listen.md)も参照。

## 実測

[R48e](../sustain48/README.md) の最大峰近辺の揺れ。初打から3打、絶対誤差を録音内で平均し録音間で中央値（dB）。S1は踏み込み、S0は無踏み各12件。同次はS1で実録と現行が同じ2〜4次の5件。改善・同値は S1 12件中、入替は基準から最強峰の次数が変化した件数。副峰は初打に4–20 Hz内で−10 dB以上、実録7件。後期は初打110–200 msに対する510–600 msのレベル変化の誤差。

|試作|S1|改善・同値|入替|副峰|同次|後期 S1|S0|M1 立上り28|M1 ERB28|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|現行|1.381|0・12|0|0|1.654|5.75|1.334|7.689|5.866|
|tuned|1.541|5・3|0|0|1.560|5.91|1.278|7.700|5.867|
|wire|1.568|3・3|0|0|1.679|5.77|1.254|7.694|5.872|
|shorter|1.501|4・3|1|1|1.602|7.14|1.279|7.704|5.862|
|longer|1.579|3・3|0|1|1.752|5.76|1.399|7.686|5.852|
|both|1.257|5・3|2|2|1.374|6.37|1.366|7.716|5.889|
|opposite|1.270|2・3|0|1|1.616|5.34|1.700|7.689|5.878|
|二極 locked|1.432|3・1|1|0|1.735|6.26|1.279|7.710|5.884|
|二極 free|1.268|4・1|2|0|1.096|6.92|1.321|7.726|5.877|

- [R49a](plan.md) の both は S1 で帯域全体の揺れ誤差も0.733→0.581、60 ms窓で1.505→1.221。初打の上昇総量の中央値0.07→1.70 dB（実録4.87）。持続後半は逆に悪化。S1 誤差の対応差平均は −0.110、wire 単独 +0.050、shorter 単独 −0.067 dB。差の差約−0.093は絶対誤差上での記述で、連成係数の推定値ではない。
- 81M は shorter で実録と同じ −6.25 Hz に峰が見えるが相対音圧は −19.1 dB（実録−4.2）、山は1回（実録3回）。both でも −6.75 Hz、−19.5 dB。93M の both の改善は2次から3次への入替を伴う。75F は both で山が2回に増えたが、揺れ誤差は1.36→2.12。峰の位置だけ合わせても解決しない。
- [R49b の二極](../pair49/plan.md) で free は同次5件の中央値を下げたが、1件で次数が変化。S1 全体で対応差平均 +0.136 dB、S0 も +0.153。今後はどの経路からどれだけのエネルギーが残るかを実録の減衰と照合する。二極の存在自体は否定できない。

## 対照と追跡

[試作別記録](../../../measurements/rd07/unison49.jsonl)に版・親、パッチ、エンジン、実行原本と録音ごとの誤差。Windows 11 AMD64 Family 25 Model 117、MSVC 19.52.37032 Release、Python 3.13.14、NumPy 2.4.6、SciPy 1.17.1、AVX2 48 kHz、C ABI 1、CLI PCM24相当、全設定1。乱数の外部指定なし。既知 MAPS RE 28演奏。各ビルドで2回ずつ、12条件×28演奏の生成と分析を再現した。異なる録音を増やしたわけではない。

- R49a 103cec6、非3弦はすべて不変。R49b b1 は親でもバッファー分割で波形差が出て停止。原因と [別の対照 R49b2](../pair49/full.md) を保存。0c360d8 の b2 では共鳴弦の退避だけ変えた reference と、同じ周波数に置いた coincident の全28演奏が完全一致。4条件×54検査で分割間一致、単弦も一致。退避の変更単独で20/28の PCM が現行から変化、最大差は24 bitの1段。揺れの対応誤差は表の精度で同じ。性能は未検査で製品に採用しない。
- 計測 ecbbc49、beats.json の SHA-256 は a1 が 5378f685ae6a9f83c5669d8e2f8db7c734a91246739d987942fa0fc2c05bc001、b2 が 5124fc83fe69abdd317b987f31dfdf3f610d4f2f253fa642ec2dd9fff04c1951。未使用データの開封なし。和音・長時間の汎化は未確認。

## 再生成

リポジトリ直下、[R48a](../strike48/cohort.md) と R48e の検算を済ませる。PowerShell で新しい出力先を使う。2回目は R49a の build_all を省略し run に verify=True、R49b2 は --verify を加える。measure は上書きせず照合する。

~~~powershell
$env:OPENBLAS_NUM_THREADS=$env:OMP_NUM_THREADS='1'
$py='artifacts/research-env/Scripts/python.exe'
& $py -B -c "from pathlib import Path; from research.experiments.unison49.model import SUITE as q; from research.experiments.strike48.cohort import run; r=Path('artifacts/rd07/u49/a1'); q.build_all(r/'engines',3,2); result=[run(r/n,r/'engines',q,n,repeat=True) for n in q.names]"
& $py -B -m research.experiments.unison49.measure artifacts/rd07/u49/a1 control tuned wire shorter longer both opposite
& $py -B -m research.experiments.pair49.full artifacts/rd07/u49/b2
& $py -B -m research.experiments.unison49.measure artifacts/rd07/u49/b2 control reference coincident locked free
~~~
