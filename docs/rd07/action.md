# R17　高音を打ったときの弦より低い響き

高音の打撃直後は、弦の基音より下にもエネルギーがある。第2期の強い高音は 1–1.8 kHz 付近で局所的な山が目立ち、その間の落ち込みが深かった。共通の機構に4つの減衰振動を追加した **shf13** を採用した。音量差や演奏全体での効果は小さく、まだ識別の手掛かりになりうる。基準 e181edf、採用した CLI と試作の対応、131条件のパラメータと失敗例を[測定表](../../research/measurements/rd07/action.json)に収めた。

## 検証したこと

[鍵盤と弦の音の分離を扱う研究](https://www.sciencedirect.com/science/article/abs/pii/S0003682X0600137X)と、[Goebl らの機構計測](https://iwk.mdw.ac.at/goebl/papers/Goebl-Bresin-Galembo_JASA2005_PianoAction.pdf#page=8)を参考に、既存の打撃の短縮、立ち上がり時間、振動モード数と配置、損失、打鍵速度、底付きの遅れを変えた。実機の底付きと打弦の順序は調整と打鍵速度にも依存する。今回の試作は鍵盤の運動を直接測ったものではない。打撃と同時に立ち上がる応答を採用し、固定または速度依存の遅れをもつ試作は単音に限定した。

- 計算は共通の筐体に対する位置依存のインパルス応答。各モードは同じ初期状態の二つの回転を異なる速さで減衰させ、その差を取る。振幅の形は exp(−αt) − exp(−4αt)、α = 0.4 (130 + 0.052 f) 毎秒。442、712、873、1510 Hz を追加し、既存の941、997 Hz の重みを10%増した。新しい駆動は MIDI 76 から94まで滑らかに立ち上げ、初速の1.18乗に比例。周波数とゲインは少数の実効モードによる近似で、実物の固有振動数を同定した値ではない。
- 開発は Plath、Iowa、MAPS NO の実録音と速度を合わせた、0.65秒の単独の初打。ペダルや乱数系列、打鍵履歴は本来の演奏とは異なる。MIDI 83–108 の 18、13、27例と、一部の条件で45–82を調べた。全期間で同じ曲や録音へ最適化する危険があるため、楽器ごとの結果を併記した。総合点一つでは採否を決めていない。
- 20–200 ms のパワーを基準に 0–32 ms の帯域全体、帯域内の下位25%点の密度にビン数を掛けた量、その二つの比を [spectral_fill.py](../../research/tools/spectral_fill.py) で調べた。背景 −94〜−22 ms に対し下位25%点が10 dB以上大きい観測を抽出した。弦の周波数ずれ、窓の漏れ、反射、暗騒音も寄与するので機構音に固有の尺度ではない。
- 8モードの edge51 は Plath 89–108 の基音下 810–1120 Hz の誤差が開発 +1.10、反復 +1.51 dB。4モードの edge00 は +0.06、+0.14。shf13 は −0.047、−0.654 dB。一方、部分音から離れた 1.8–5 kHz は +0.040、+0.059 dB。shf41 は反復 Plath、shf30 は反復 C5 で打撃 ERB が悪化した。中音まで広げる案は Iowa での悪化があり保留した。

## 3秒の単音で照合

MIDI 77–108 の平均絶対誤差 dB。0–20 ms の40 ERB 帯域の誤差とその変化の鍵単位再抽出95%区間を記す。右の2列は各誤差の変化で、正は悪化。反復群も7試作の比較に使ったため、外部検証に数えない。

| 群 | 数 | 打撃 ERB の前後 | 差の区間 | 打撃音量 | 5窓 ERB |
|---|---:|---:|---:|---:|---:|
| Iowa 開発 | 16 | 6.572 → 6.306 | −0.429〜−0.153 | +0.063 | −0.054 |
| Plath 開発 | 22 | 3.819 → 3.801 | −0.108〜+0.076 | +0.016 | −0.002 |
| C5 反復 | 6 | 5.024 → 4.853 | −0.281〜−0.062 | −0.007 | −0.035 |
| Iowa 反復 | 58 | 6.331 → 6.147 | −0.243〜−0.127 | +0.010 | −0.038 |
| Plath 反復 | 10 | 3.814 → 3.768 | −0.193〜+0.113 | +0.065 | −0.007 |

MIDI 83–108、1–1.8 kHz における下位25%点と全体の比の誤差は、反復 Iowa 44件で 5.799 → 4.871、Plath 8件で 5.179 → 4.170 dB。C5 は背景を測れない。採用候補と R15、R16 を合わせた impact17 は単音301 WAV のハッシュが試作 shf13 と一致した。MAPS の開発演奏で cap15 と比較すると、NO、ST、RE のスペクトル誤差は 0.004–0.011 dB 減り、包絡誤差は 0.003–0.005 dB 増えた。設計側の非盲検のモノ試聴では、高い金属的な余韻が残り、試作同士の微小な差は判別が難しかった。

## 追試

[第2期](phase-2.md)と同じ実録音、devphase2、checkphase2、mapsdevphase2 を準備する。選択したモデルは通常のビルドの [action.h](../../engine/physics/action.h) で再現できる。探索を再現する場合は空の build-rd-pulse に e181edf を展開し、測定表 scripts のファイルをそこに置く。探索専用の環境変数、待ち時間の実装は製品には含めない。

~~~powershell
git archive --format=zip --output=out/rd07/e181edf.zip e181edf
Expand-Archive out/rd07/e181edf.zip build-rd-pulse
python -X utf8 -c "from pathlib import Path;import json; scripts=json.load(open('research/measurements/rd07/action.json'))['scripts']; [Path('build-rd-pulse',k).write_text(s,encoding='utf8') for k,s in scripts.items()]"
cmake -S build-rd-pulse -B build-rd-pulse/obj -A x64
python build-rd-pulse/probe.py build refs sweep
python build-rd-pulse/follow.py
python build-rd-pulse/refine.py
python build-rd-pulse/finalists.py base edge51 edge22 edge00 height2
python build-rd-pulse/upper.py build scan
python build-rd-pulse/upper.py shf13 shf41 shf30
python build-rd-pulse/kk.py
python research/tools/spectral_fill.py out/rd07/devphase2 out/rd07/devp17shf13 out/rd07/p17-dev.json
python research/tools/spectral_fill.py out/rd07/checkphase2 out/rd07/checkp17shf13 out/rd07/p17-check.json
~~~

kk.py の selection.json は短い単音での探索結果。全体の再集計用 publish.py は別途 cap15 と impact17 の通常ビルドの測定を読み、同名の測定表を再生成する。独立した作業先でのみ使う。
