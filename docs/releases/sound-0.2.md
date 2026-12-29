# Atelier 0.2.0 の音質・演奏応答　2026-12-12

> 以下は旧版の制作記録。現在の examples の演奏と数値は [0.3.0 の比較](expression.md) を参照。

**判定は実用試験版。** 旧版より低音のうなり、打鍵直後の強弱、余韻での音色変化が実録音に近づいた。一方、実録音と合成音を伏せた試聴では GPT が12組すべてを識別した。強く打った高音が鐘のように伸びる例や、中域の響きが均質な例が残る。人による自然さの評価と実鍵盤での演奏感は未検証で、実際のピアノに迫る聴感を達成したとは判定していない。

配布版は **bronze**。現行の結果は[採用版の比較](#採用版の比較)と[ブラインド試聴](#試聴で分かったこと)を参照。以下では [0.1.0](results.md) の第7版を `seventh`、途中で固定した候補を `rail`、その後低音の弦と中高音の部分音を調整した候補を `ring` と記す。[物理モデルと近似](../acoustics/model.md)と[機器設定・負荷指標の定義](../guide/windows.md)を併せて参照。

## 比較対象と測定方法

外部の録音を使うのは比較とパラメータ推定に限る。音源はすべての音を打鍵から計算し、外部音声を読み込まない。

| 録音 | 件数 | 使い方 |
|---|---:|---|
| [Iowa の Steinway Model B](../acoustics.md)、A・B0・C | 49 | 開発中の音色と強弱の調整 |
| 同じ個体の F | 21 | 旧版の検証群。今回は伝達特性の推定にも使用 |
| 同じ個体の D・G | 42 | rail を固定後に比較。その後の改良に結果を使用 |
| 同じ個体の E・B（各1〜7） | 42 | ring を固定するまで保留。その後の高音の調整に使用 |
| 同じ個体の変ホ・変ト | 15 | 既存の9件と合わせて別個体との差を推定 |
| [Alexander Holm 録音の Yamaha C5](../second_piano.md) | 24 | 別の楽器と収録環境での検査。各候補を比較 |
| 同じ Steinway の変ニ・変イ・変ロ（各3〜7） | 45 | crown を固定した後に初めて比較 |

計238件の録音。強弱は pp / mf / ff とベロシティ 32 / 76 / 116 を仮対応させ、各5秒間、ペダルなしで合成した。ハンマーの実測速度、マイク位置、録音ゲイン、室内音響の差を分離できない。結果を見た群は次の調整で未知の録音として扱わない。

### 途中の候補と録音の差

[全群の集計](../../research/measurements/paired.txt)から抜粋。値は対応する録音との平均絶対誤差で、小さいほど録音に近い。基準音量は打鍵後20〜200 ms、減衰はその音量から900〜1100 ms、2100〜2450 ms への変化量。重心と非調和性係数 B の誤差は録音値に対する割合。部分音は第1〜8次のうち録音で全帯域比が −40 dB 以上のもの。B と部分音は3版と録音すべてで測れた組だけを比較した。詳細は[測定の定義](../acoustics.md)と[共通集合の処理](../../research/tools/paired.py)を参照。

| 指標 | E・B 件数 | seventh | rail | ring | C5 件数 | seventh | rail | ring |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 音程 cent | 39 | 5.33 | 5.29 | 5.02 | 24 | 1.90 | 1.91 | 2.18 |
| スペクトル重心 % | 39 | 17.88 | 14.59 | 13.05 | 24 | 26.26 | 22.22 | 24.05 |
| 2 kHz 以上の比率 dB | 39 | 6.73 | 4.81 | 4.80 | 24 | 6.31 | 6.37 | 5.93 |
| 1秒減衰 dB | 39 | 4.50 | 3.38 | 3.63 | 24 | 3.25 | 3.25 | 3.56 |
| 2.275秒減衰 dB | 39 | 5.13 | 4.96 | 4.85 | 24 | 3.54 | 3.33 | 3.38 |
| 非調和性係数 B % | 29 | 26.13 | 20.78 | 21.79 | 20 | 35.53 | 29.61 | 28.41 |
| 部分音の比率 dB | 202 | 4.72 | 4.50 | 4.50 | 143 | 6.80 | 5.92 | 5.98 |
| ff と pp の強弱幅 dB | 13 | 3.90 | 2.99 | 3.05 | 8 | 9.54 | 9.78 | 9.84 |

主集計では MIDI 105 以上と録音の音程推定不能・平均律との差が55 cent を超えるものを除外した。E・B では B7 の3件が対象外。D・G の有効41件では、重心誤差は 19.62 → 11.29 → 10.52%、1秒減衰誤差は 3.81 → 3.24 → 3.07 dB。C5 では旧版から重心や部分音が改善した一方、音程、1秒減衰と強弱幅が悪化した。

実ピアノ同士の差の目安も調べた。[同じ8鍵×3強度にそろえた比較](../../research/measurements/instruments.txt)では、Steinway を基準にした重心誤差は C5 が 19.10%、ring が 10.68%。C5 を基準にすると Steinway が 29.61%、ring が 24.05%。一方、2.275秒減衰の差は実機間 3.21 dB に対し、ring はそれぞれ 3.41 / 3.38 dB。重心の差が2台の差より小さくても、その音を自然に感じるとは限らない。

### 時間変化と残る外れ値

- [打鍵直後の測定](../../research/measurements/onset-reserve.txt)では E・B の MIDI 45〜104 の30件を 0〜4、4〜12、12〜25、25〜50 ms に分割した。55 Hz 以上の音量の誤差は旧版から ring で 2.95 → 1.98 dB。6〜11.5 kHz は 9.06 → 6.39 dB だが、25〜50 ms に限ると 6.04 → 7.91 dB に悪化した。録音で打鍵前より10 dB 以上大きい高域の窓は120件中50件で、この範囲に限ると 7.83 → 5.86 dB。
- [音量の推移](../../research/measurements/evolution-reserve.txt)は50〜150 ms を基準に100 ms ごとに測定した。E・B の39件で、0.2〜0.7秒の中心時刻の平均誤差は 5.6 → 2.8 dB、0.8〜2.3秒は 5.3 → 4.3 dB。1秒付近の 2 kHz 以上が打鍵前より10 dB 以上大きい MIDI 88 未満の18件では高域レベルの誤差が 15.8 → 6.7 dB。左右差と左右和のレベル比の誤差も 11.6 → 6.7 dB に縮んだが、ring は録音より左右の差が小さい。
- 同じ B6 の ff でも[録音](../../research/measurements/acoustic-iowa-reserve.csv)の重心 1959 Hz に対し [ring](../../research/measurements/acoustic-ring-reserve.csv) は 1956 Hz と近いのに、1秒での音量変化はそれぞれ −34.07 / −18.65 dB、2.275秒では −50.37 / −32.23 dB。pp の1秒は −19.63 / −19.78 dB。強打の余韻が長く、全強度に同じ減衰を足すと弱音にも影響する。2 kHz の境界付近では基音のわずかな位置の違いでも高域比が変わる。

うなりや部分音ごとの減衰で、同じ鍵の中でも音色が変わる。[部分音の変化量](../../research/tools/partial_motion.py)は 0.1〜2秒の100 ms 窓ごとに、4.1 kHz 未満かつ第40次までの各部分音のパワー比を求め、隣の窓との差の絶対値の和を18区間で平均して100倍した値。下表は [E・B の結果](../../research/measurements/partial-motion.txt)で、左は各群の中央値、右は同じ鍵と強度で対にした誤差の平均。すべての音で変化量を増やすことは目標にしない。

| MIDI 鍵 | 件数 | 録音 | seventh | rail | ring | 誤差 seventh | 誤差 rail | 誤差 ring |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 21〜28 | 3 | 6.14 | 2.93 | 3.22 | 4.91 | 5.09 | 4.20 | 2.37 |
| 29〜40 | 6 | 16.95 | 3.94 | 7.02 | 12.99 | 13.75 | 11.06 | 5.79 |
| 41〜59 | 9 | 18.06 | 6.37 | 11.59 | 15.23 | 9.30 | 6.72 | 5.17 |
| 60〜72 | 6 | 18.02 | 9.88 | 7.04 | 10.48 | 8.64 | 8.77 | 5.40 |
| 73〜87 | 6 | 1.54 | 0.48 | 3.11 | 8.45 | 7.92 | 7.18 | 7.14 |

低音と中音では ring が改善した。73〜87 の中央値は録音より変化が過剰で、件数も少ない。全域で実機と同じうなりを再現したとは言えない。

## 何を変更し、何を採用しなかったか

途中の版は [measurements](../../research/measurements) の `acoustic-試行名.csv` と `acoustic-試行名-validation.csv` に保存した。ここでの比較はその時点の各版で検出できた部分音を使用し、上の3版共通の集計と件数が異なることがある。

| 試行 | 測定と判断 |
|---|---|
| polar | 響板に垂直な振動と、減衰が遅い接線方向の振動を並列に計算。初期の減衰と余韻の両方を調整できるようになった |
| felt → transfer | 強打で接触幅を大きく変えると [A5 の mf が −30.98 dBFS、ff が −39.84 dBFS](../../research/measurements/acoustic-felt.csv) に逆転。高次モードの放射量を打鍵強度に応じて調整し、再打鍵で3 ms かけて切り替えた。開発群で強弱幅の誤差が 8.93 → 3.91 dB |
| split → tangent | 基音に第2の接線方向の成分を加えるだけでは干渉で深い谷ができた。周波数差と分配を鍵域ごとに見直し、開発群の1秒減衰誤差を 4.08 → 2.61 dB に抑えた |
| frame → mobility | 筐体と短い弦などの32モードを加え、F の重心誤差が tangent の 18.46% から 14.66% に低下。さらに[開発群の311個の部分音から推定](../../research/tools/fit_board.py)した共通の伝達特性を控えめに適用。部分音誤差は開発群で 4.40 → 3.52 dB、F で 5.18 → 4.36 dB |
| voicing | 5強度の試験を全127強度に広げると、C1 の強打で再接触を早く打ち切るための音量逆転が見つかった。ハンマーとの距離だけで止める処理をやめ、残る振動から今後の打点変位の上限を計算して判定した |
| space → blend → rail | 弦の変位と速度の左右への分配、短い全域通過フィルターと打撃の伝わり方を変更。広げすぎた space では F の重心誤差が 20.84% まで増加。側方成分と衝撃の強さを抑え、rail で 15.69% に戻した |
| wound → settle → ring | 低音のユニゾンのずれを広げると余韻が残りすぎた。損失を再調整し、開発群の2.275秒減衰誤差が 3.77 → 3.36 dB に低下。さらに中高音の第2〜4部分音の寿命を延ばした ring では 3.43 dB。低中音の部分音の動きを重視して ring を選んだ |

## 採用版の比較

採用した音源は **bronze**。先に固定した ring に高音弦の過渡応答と速度依存の損失を加えたものを crown、さらに低弦の縦振動を加えたものを bronze と呼ぶ。以下は[採用版の共通集合](../../research/measurements/paired-release.txt)と[黒鍵の比較](../../research/measurements/treble.txt)。各セルは 0.1.0 → 0.2.0 の平均絶対誤差。部分音と非調和性は比較する版によって共通集合が変わる。

| 対象 | 重心 % | 2 kHz 以上の比率 dB | 1秒減衰 dB | 2.275秒減衰 dB | 部分音 dB | B % |
|---|---:|---:|---:|---:|---:|---:|
| A・B0・C 有効40件 | 14.43 → 10.63 | 6.15 → 3.79 | 2.25 → 2.42 | 3.55 → 2.84 | 4.54 → 3.58 | 10.66 → 9.59 |
| F 21件 | 30.49 → 15.35 | 6.29 → 3.61 | 5.13 → 3.81 | 6.16 → 3.82 | 5.86 → 4.32 | 22.54 → 18.65 |
| D・G 有効41件 | 19.62 → 10.48 | 6.19 → 3.95 | 3.81 → 3.06 | 5.39 → 4.01 | 4.98 → 4.47 | 17.90 → 12.79 |
| E・B 有効39件 | 17.88 → 13.20 | 6.73 → 4.57 | 4.50 → 2.71 | 5.13 → 3.42 | 4.65 → 4.46 | 26.61 → 22.19 |
| 変ニ・変イ・変ロ 有効41件 | 22.37 → 10.64 | 6.02 → 4.64 | 5.31 → 4.72 | 7.09 → 5.46 | 4.97 → 4.29 | 14.91 → 11.87 |
| 別個体 C5 24件 | 26.26 → 24.17 | 6.31 → 5.86 | 3.25 → 3.54 | 3.54 → 3.17 | 6.80 → 6.05 | 35.53 → 29.63 |

改善が小さい項目や悪化もある。C5 では音程の平均絶対誤差が 1.90 → 2.22 cent、強弱幅が 9.54 → 9.71 dB。E・B では 5.33 → 5.09 cent、3.90 → 3.21 dB。個体差への対応には、同一条件で録った音とハンマー速度の組が不足している。

### 高音の打撃と減衰

- wire では高音弦の共通損失とユニゾンのずれを一律に増やした。開発群の MIDI 88〜104 の300 ms 平均変化が録音 −5.8 dB に対し −12.0 dB まで落ちた。flash では短い出力補正を加えたが、再打鍵時に残振動も拡大する恐れがある。crown はハンマーが別途駆動する短寿命のモードと、打弦速度に応じて増える損失を用いる。[物理式](../acoustics/model.md)を参照。
- B6 の ff の変化は [crown](../../research/measurements/acoustic-crown-reserve.csv) で1秒 −25.21、2.275秒 −41.65 dB。ring と録音の差がそれぞれ約 6.6、9.4 dB 縮んだ。それでも録音より長く響き、pp の1秒は −21.96 dB と逆に短くなった。MIDI 60 以上は bronze でも同一。E・B の[連続した音量推移](../../research/measurements/evolution-crown.txt)の初期・後期誤差は 2.4 / 3.4 dB に低下し、[冒頭50 ms](../../research/measurements/onset-crown.txt)の広帯域は 2.34 dB へ後退した。
- crown 固定後に[黒鍵45テイク](../../research/measurements/acoustic-iowa-treble.csv)を追加した。変イ7の mf と変ロ7の全強度を検出条件で除外。1秒の誤差は ring → crown で 5.44 → 4.72 dB、2.275秒は 6.72 → 5.46 dB。背景雑音を10 dB 以上上回る区間に絞ると、1秒34件が 5.15 → 4.41、2.275秒26件が 5.35 → 4.23 dB。弱打の1秒9件は 4.82 → 5.04 dB へ悪化。重心誤差も 10.02 → 10.64% に増えた。
- field は各モードの観測位相と室内の反射量を変え、左右の広がりを増やした。F の1秒誤差は 3.81 → 4.86 dB となり、試聴でも明確な利点を確認できず見送った。

### 低音の縦振動

[和周波数の測定](../../research/tools/longitudinal.py)で、強打時に部分音の間の成分が実録音より数十 dB も弱い例を見つけた。0.1.0 で保留した方式を見直し、入力モードの次数差を0〜3まで計算して、張力変化と縦振動の最初の3モードを駆動した。試作 strain と along は響板の実験設定がオブジェクトファイルに残っていたため参考記録に限る。重複した旧版のキャッシュも比較から外した。全体を再ビルドし、crown と同じ響板で測り直した結果が次の表。

60〜660 ms の信号に Blackman-Harris 窓を掛け、各録音・合成の基音と B から各周波数を予測した。和周波数が 5.9 kHz 以下で、横振動の部分音から分離できる帯域の合計パワーを 20 Hz〜16 kHz に対する dB で求めた。共通の次数があり、録音側で発音前の背景音を10 dB 以上上回る項目で比較した。合成音が小さい場合も対象に含めた。値は crown → bronze の平均絶対誤差。

| 比較群 | 同じ部分音の2倍 | 隣り合う部分音の和 |
|---|---:|---:|
| [開発群とF](../../research/measurements/combination.txt) | 18.90 → 5.94 dB（19件） | 28.51 → 11.49 dB（22件） |
| [D・G](../../research/measurements/combination-dg.txt) | 18.17 → 6.64 dB（13件） | 23.43 → 6.93 dB（14件） |
| [E・B](../../research/measurements/combination-eb.txt) | 20.49 → 8.65 dB（12件） | 24.99 → 6.25 dB（11件） |

3群すべてでこの差が縮まり、全鍵負荷試験の余裕が残ったため採用した。1秒後の広帯域レベルなどにはほとんど影響せず、試聴でも区別は難しかった。周波数の一致を根拠に録音側の成分がすべて縦振動に由来すると断定できない。

## 試聴で分かったこと

**以下は Codex の音声入力を使った GPT の試聴。人の試聴結果は含まない。** 順序を無作為にし、採点前に正解を伏せた。音声入力への変換、暗騒音や収録環境の差が手がかりになりうる。繰り返し独立した人の評価や統計的な有意差の確認は行っていない。

1. **実録音 X に近い候補を選ぶ。** 先に X を提示し、その後に旧候補と新候補を順不同で提示した。各音2.5秒、16 kHz モノラルで立ち上がり付近の RMS をそろえた。各群14鍵、鍵ごとに3段階のうち1強度。自然さは各候補を1〜5で採点した。

   | 録音群 | 旧候補が近い | 新候補が近い | 同点 | 自然さの平均 旧 → 新 |
   |---|---:|---:|---:|---:|
   | [D・G](../../research/measurements/dg-listening.csv)　seventh → rail | 1 | 12 | 1 | 2.57 → 3.50 |
   | [E・B](../../research/measurements/eb-listening.csv)　rail → ring | 2 | 2 | 10 | 2.57 → 2.71 |

   [黒鍵15組](../../research/measurements/treble-listening.csv)では ring 1、crown 4、同点10、自然さの平均は 2.53 → 2.67。低音の強打に絞った [D・E・G・B 1〜3 の12組](../../research/measurements/bronze-listening.csv)では crown と bronze が全組同点、各 2.75。最初の比較に比べて後半は優劣のつかない組が多く、測定した変化のすべてを聞き分けられたわけではない。各行で音域、鍵、強度が違うので、行間で自然さの点数を直接比較できない。

2. **実録音と合成音の一対から録音を選ぶ。** ステレオで RMS をそろえた後に24 kHz モノラルで入力した。[D・G と rail](../../research/measurements/listen-codex3.csv)、[E・B と ring](../../research/measurements/listen-codex4.csv) の各12組とも12組正解。自然さの中央値は録音 5、合成 3。合成では中域が笛のように一本に聞こえる、高音の金属的な余韻が単調、低音が早く丸くなるという指摘が残った。録音の背景音を手がかりにした回答もある。録音側に似せて雑音を追加すると識別を難しくできても、楽器の表現力が改善したかを判断できない。

   [D・G と crown](../../research/measurements/listen-codex5.csv)も12/12、中央値は録音4、合成3。背景音の影響を調べるため、[短縮比較](../../research/tools/masked.py)では同じ12組を 45〜9600 Hz に制限、冒頭1.35秒だけを残して再度 RMS を合わせ、両方に RMS 比 −41 dB の帯域制限した独立の雑音を加えた。これは試験専用の処理。最初の[短縮試聴](../../research/measurements/listen-masked5.csv)は11/12だったが、実録音が先に来たのが10組あった。各6組に均等化して[別の GPT 評価役で再試験](../../research/measurements/listen-balanced5.csv)しても12/12。長さと帯域も変わるため、背景音のみの効果は分離できない。

   最後に[採用版 bronze と E・B](../../research/measurements/listen-codex6.csv)で、通常の2.5秒の対を順序各6組で別の GPT 評価役が試聴。**12/12、録音4.5、合成3**。中域の音が均質で笛に近いこと、余韻で細かく動く成分が乏しいことが依然として手がかりになった。試行ごとの正解は測定フォルダーの同名 JSON に保存した。これらは同じ環境の AI 評価であり、独立した複数の人による試験ではない。

### 楽曲での比較

4曲を同じ楽譜から再度合成した。MIDI は旧版とバイト単位で一致。全曲で左右いずれかがピーク制御の開始値 0.68 を超えたフレームは0。リンク先は bronze の全曲と各区間の測定値。試聴したのは抜粋で、全編を通した聴感は未評価。

| 曲 | 旧版 ピーク / RMS dBFS | bronze ピーク / RMS dBFS | 比較 WAV 内の旧版 → bronze の開始秒 |
|---|---:|---:|---:|
| [雨上がりのホーム](../../research/measurements/platform-bronze.json) | −17.70 / −35.35 | −18.72 / −38.42 | 0 → 10 |
| [引き潮の灯](../../research/measurements/tide-bronze.json) | −10.34 / −30.80 | −11.29 / −32.95 | 20 → 29 |
| [最終便のあとで](../../research/measurements/tram-bronze.json) | −8.63 / −26.56 | −7.38 / −28.18 | 38 → 47 |
| [糸車](../../research/measurements/spindle-bronze.json) | −11.38 / −26.90 | −13.00 / −28.00 | 56 → 65 |

配布用の `Atelier-AB.wav` は4曲の冒頭または途中から同じ区間を取り、曲ごとに新旧の RMS を合わせ、間に1秒の無音を入れた。実録音は含まない。比較用は48 kHz、16 bit ステレオ、通常の書き出しは48 kHz、24 bit ステレオ。演奏の設計と改訂は[制作時の記録](../guide/composition.md)に残した。

## タッチ・ペダル・実時間処理

[全鍵・全強度試験](../../research/measurements/dynamics-bronze.jsonl)は 44.1 / 48 / 96 kHz で各 88 × 127、計33,528打鍵。単音の20〜200 ms の RMS がベロシティ増加で下がる例は0件。同じ強度の隣接鍵の最大差は 4.328 dB で、この試験で設定した 6 dB の上限以下。別の[モデル試験](../../research/measurements/model-bronze.jsonl)でベロシティ 32 と 116 の音量差は最小 17.56 dB。実演奏での連打や人が感じる音量の均一さまでは示さない。

48 kHz、MIDI 48、強度79で125 ms 後に離鍵し、打鍵後500〜750 ms を測った。ダンパーペダルの値 0 / 64 / 127 で −70.84 / −60.94 / −37.81 dBFS。ソステヌートは離鍵前に踏むと −37.55、離鍵後では −70.84 dBFS。別の MIDI 40 の保持音で共鳴経路を有効・無効にした差分は無効時の信号比で −22.31 dB。ペダル効果が切り替わることを確認した。実機の離鍵や踏み替えの録音との照合は残る。

[rail の実時間試験](../../research/measurements/host-rail.jsonl)で88鍵の平均負荷 52.69%、最大 103.35%、処理時間超過1回を観測した。弦の更新を CPU に応じて4並列の SSE と8並列の AVX2 から選択し、損失がゼロのダンパーの乗算を省き、共鳴の3モードを並列化した。半踏みでの再打鍵を含む[両経路の差](../../research/measurements/simd-bronze.jsonl)は響板に入る前の全鍵で最大 −89.68 dB（SSE 出力に対する差分エネルギー比）。AVX2 非対応の実機での処理余裕は未測定。

Windows 11、Ryzen 7 260、WASAPI 96 kHz、周期1,024フレームで [bronze を再測定](../../research/measurements/host-bronze.jsonl)。CC64 を最大にして押鍵し、各条件で600回再打鍵。実デバイスに渡す段階で無音指定を付けた。負荷は生成した音の長さに対する処理時間の比率である。

| 同時押鍵 | 処理区間 | 平均 / 最大負荷 | CPU 1コア換算 | ワーキングセット | 入力待ち平均 / 最大 |
|---:|---:|---:|---:|---:|---:|
| 8 | 1,638 | 7.71 / 12.58% | 7.51% | 14.13 MiB | 5.13 / 10.76 ms |
| 32 | 1,634 | 16.62 / 27.20% | 16.76% | 14.20 MiB | 5.11 / 10.74 ms |
| 88 | 1,660 | 35.19 / 66.04% | 34.93% | 14.20 MiB | 5.83 / 10.74 ms |

[crown](../../research/measurements/host-crown.jsonl) の88鍵負荷は平均29.88%、最大60.47%。縦振動の追加後は平均で約5.3ポイント増えた。bronze の計4,932区間で処理時間超過、起床間隔超過、バッファ空転、非有限値、入力取りこぼしは各0。平均キュー残量は 8.53 ms。入力待ちはアプリ内での投入から処理開始までを測っており、物理鍵盤からスピーカーまでの実遅延や出力波形の連続性は未測定。旧候補と新候補には音色と実行時の条件差もあるため、負荷の改善幅すべてを SIMD に帰属させることはできない。

6件の CTest が合格。採用版で再びレンダーした単音214条件の SHA-256 が各測定時と一致し、4曲すべてのフル WAV と MIDI も再書き出し時にバイト単位で一致した。同じ鍵と強度を複数の録音に照合するので、単音の合成条件の数と録音の数は異なる。曲は抜粋を比較した。「引き潮の灯」の重なる音では自然な余韻に近づいたが、「糸車」の速い二声では音の立ち方が揃って聞こえた。

## 再現手順

[ビルド](../../README.md)後にリポジトリ直下で実行する。Release の自動試験は楽譜、モデル、強弱、SIMD、CLI、4曲の全6件が通った。CTest の強弱試験は 48 kHz だけなので、全周波数の確認には下のループを使う。最後のコマンドは出力機器が必要。

~~~powershell
ctest --test-dir build -C Release --output-on-failure
foreach ($rate in 44100,48000,96000) { .\build\Release\dynamics.exe $rate }
.\build\Release\simd_test.exe
.\build\Release\model_test.exe
.\build\Release\host_test.exe --soak
~~~

保存済みの数値と回答は[測定用 Python 環境](../acoustics.md)で再集計できる。下記は録音のダウンロードを行わない。

~~~powershell
python research/tools/paired.py
python research/tools/paired.py --crown
python research/tools/paired.py --release
python research/tools/treble.py --report
python research/tools/longitudinal.py --self-test
python research/tools/treble.py --score research/measurements/treble-key.json research/measurements/treble-listening.csv
python research/tools/compare_listening.py --score research/measurements/bronze-key.json research/measurements/bronze-listening.csv
python research/tools/instruments.py
python research/tools/fit_board.py
python research/tools/compare_listening.py --score research/measurements/dg-listening-key.json research/measurements/dg-listening.csv
python research/tools/compare_listening.py --score research/measurements/eb-listening-key.json research/measurements/eb-listening.csv
~~~

新しい版で E・B を調べる例。初回の `--fetch` は参照録音の取得にネット接続を使う。実行名 `local02` と試聴名 `listener01` は未使用のものにする。D・G には `--test-set` を指定する。別個体は [C5 の手順](../second_piano.md)を参照。過去のすべての試作ソースや録音を配布してはいない。

~~~powershell
python research/tools/acoustics.py --reserve --fetch
python research/tools/acoustics.py --reserve --run local02
python research/tools/evolution.py --reserve local02
python research/tools/onset.py --reserve local02
python research/tools/partial_motion.py --reserve local02
python research/tools/acoustics.py --reserve --listen local02 listener01
~~~

`build/reference/listen-listener01` の12組をステレオで聴き、正解ファイルを開かずに `responses.csv` の録音側 A/B と各音の自然さ 1〜5 を記入し、`python research/tools/acoustics.py --score listener01` で集計する。2候補の比較には両方の WAV と測定表を用意し、`python research/tools/compare_listening.py --reserve --prepare local02 local03 compare01` を使う。生成先の `comparison-compare01` で各試行の X の後に聞こえる A と B のどちらが近いかを `A`、`B`、`tie` で記録して、上の採点例と同様に正解と回答ファイルを渡す。

試聴用に生成したフォルダー内の audition.html を開くと、音源名を伏せたまま採点と CSV 保存ができる。採点には同じフォルダーの answer-key.json を回答後に選ぶ。外部送信は行わない。Chrome での動作確認はローカル HTTP とミュート再生で実施し、12ファイルの読み込み、再生時刻の進行、回答保存、採点を確認した。file スキームでの起動と実際のスピーカー出力はこの試験の対象外。自動操作の回答は音質の評価に含めていない。

追加の再現方法は以下の通り。前提として各試行の WAV と参照録音のキャッシュが必要。黒鍵の --fetch のみ通信する。--run bronze は未作成のキャッシュで実行し、既存の表がある場合はハッシュを検査する。

~~~powershell
python research/tools/treble.py --fetch
python research/tools/treble.py --run bronze --exe build/Release/atelier.exe
python research/tools/longitudinal.py crown bronze
python research/tools/longitudinal.py --test-set crown bronze
python research/tools/longitudinal.py --reserve crown bronze
python research/tools/compare_listening.py --bass --prepare crown bronze localbass
python research/tools/masked.py listener01 short01
~~~

次の判定では強打時の高音の減衰、低音の金属的な成分の動き、ペダルと離鍵を優先する。打鍵速度とペダル位置を記録した単音・和音・連打を同じ配置で収録し、収録系の違いが手がかりになりにくい条件で複数の人が試聴できれば、音色の差と録音条件による差を切り分けやすくなる。
