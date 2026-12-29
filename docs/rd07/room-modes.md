# R18a　室の共振と左右への散乱

[第3期](phase-3.md)で残った課題のうち、離鍵後の中域と左右の広がりを対象とした。比較基準は F1（c7eb5db）。設計に使ったのは合成インパルスから求める伝達特性だけ。選んだ案を既知の開発群、反復群の実録音に対して測った。**既定の室は維持する。** 反射に固有の強い共振を軽減できても、隣り合う鍵の定位や別のピアノの減衰に悪影響があった。[試作コードと測定表](../../research/measurements/rd07/room-modes.json)、[伝達の計算](../../research/tools/room_modes.py)、[対照となる鏡像法の試作](earlyroom.md)。

## 帰還だけを変えるとどうなるか

[Dal Santo らの残響の色付けの研究](https://arxiv.org/abs/2402.11216)、[散乱行列](https://arxiv.org/abs/1912.08888)、[全域通過の遅延網](https://arxiv.org/abs/2007.07337)を参考にした。左右の信号 u を8本の経路へ分配し、遅延後の信号 q を混ぜて戻す。D を各経路の分数遅延込みの低域通過、L を経路ごとの減衰、B を2入力の分配、A を L 込みの帰還、C を読出しとして、q = D(Aq + Bu)。単位円上の各周波数でこの8元の連立方程式を解いた。反射の伝達行列は C(I − DA)⁻¹DB。既存の[室](../../engine/acoustics/room.h)の第一段に限る。出力の帯域補正、ホール側の経路、ピアノ本体の放射は含めない。

1. A 系列は直交行列 U を反転・置換した Householder または正規直交 Hadamard とし、A = UL を比較した。さらに E = B/2、s² = 1−g² として、行列の4ブロックを順に (I−(1−g)EEᵀ)U、sE、−sEᵀU、gI とする2ポートも比較した。損失を除くと全体が直交する。内部状態を 2/s 倍し直達を1にそろえると、実装は A = (I−(1−g)EEᵀ)UL、C = −s²EᵀUL/(2g)。全域通過は損失も帯域補正もない仮想的な場合の性質。実際の出力には残らない。
2. B 系列は経路長・入力・読出しを F1 に保ち、帰還だけを A = (cos θ I + sin θ K)(J/4−I)L とした。J は全要素1、K は Kᵀ = −K の符号付き置換。直交する2軸ずつを回すので損失前の二乗和を保つ。L は r で 0.753 I、f と s で各経路の時間に応じて振幅が 60 dB 落ちる時間を 0.68、0.90 秒に指定。低域通過の損失はこれと別。
3. 48 kHz、A は8種類 × 768候補。B は3損失 × 6角度 × 336候補。35–3500 Hz 間の768点で直達込みの周波数むら、反射の強さと偏り、ピークなどを採点。上位20または16候補を 0.83 Hz 刻みで再計算し、各群の最上位を35 Hz 以上3800 Hz 未満、0.25 Hz 刻みで記録した。極大の真値や聴覚試験の成績を示す数値ではない。

| 候補 | 反射の平均パワー dB | 直達込みの最大特異値 dB | 直達込みの標準偏差 dB | 近接ステレオ試験 |
|---|---:|---:|---:|---|
| F1 | −10.209 | 4.834 | 1.258 | 通過 |
| port | −10.233 | 2.156 | 1.174 | 不通過 |
| r30 | −10.223 | 4.157 | 1.253 | 通過 |
| s45 | −9.957 | 4.722 | 1.301 | 通過 |

平均パワーと標準偏差は同相と逆相の2入力に対して集計。標準偏差はそれぞれ dB に変換してから求めて平均。A の8案は近接ステレオ試験に全て不合格。port48 はホールの残り方でも不合格。B の18案は 48 kHz の簡易試験で絞り、8案を 44.1、48、96 kHz の既存の室、近接、ホール試験に通した。後者の8案はすべて通過。F1 の経路を使った対照が開発用103音の WAV で完全一致。F1 を行列通りに再記述した対照 orig には演算順序と読出し定数の丸め差があり、最大で24 bit の1段分の差を検出した。

## 実録音による検証

下表は F1 に対する平均絶対誤差の変化量 dB。正が悪化。[MAPS](maps.md)の反復399件。離鍵後は制音後320–450 ms、SNR は同区間で実録が背景を10 dB以上上回る事例だけ。音域も打鍵の組合せも重なるので行が独立とはみなさない。

| 候補 | 奏法 | 包絡 | スペクトル | 2 kHz以上 | 側方 | 離鍵後 | 同 SNR 条件 |
|---|---|---:|---:|---:|---:|---:|---:|
| r30 | 普通 | +0.019 | +0.030 | −0.049 | −0.156 | +1.641 | +0.555 |
| r30 | 短打 | −0.015 | +0.049 | −0.028 | −0.049 | +0.089 | +0.059 |
| r30 | 連打 | −0.077 | +0.030 | −0.101 | −0.098 | +0.104 | −0.465 |
| r30 | 同時 | −0.100 | −0.044 | −0.115 | −0.063 | −0.015 | −0.028 |
| s45 | 普通 | −0.030 | +0.016 | −0.034 | −0.216 | +1.597 | −0.043 |
| s45 | 短打 | −0.107 | +0.007 | −0.119 | −0.139 | −0.327 | −0.461 |
| s45 | 連打 | −0.053 | +0.023 | −0.103 | −0.163 | −0.056 | −0.261 |
| s45 | 同時 | −0.121 | −0.074 | −0.139 | −0.073 | −0.250 | −0.253 |

- 連打の再上昇では r30、s45 の開発で −0.211、−0.273 dB、反復で +0.001、+0.014 dB。開発の制音後100–300 ms の中域誤差は F1 7.404、r30 7.053、s45 6.842 dB（26例）。反復での改善が小さく、[機構と弦の検証](restrike.md)を継続する。
- 反復単音の Plath、Iowa、C5 の順に、s45 の幅は −0.087、−0.168、−0.087 dB、左右バランスは +0.068、+0.175、+0.366 dB。r30 も3機種とも同じ方向。C5 の850–1050 msは r30 +0.692、s45 +0.435 dB。s45 の PCD 反復5区間も側方 −0.115、包絡 +0.030、帯域 +0.018 dB。Aalto の無踏みは r30 +0.152、s45 +0.087 dB、全踏みは +0.428、−0.040 dB。
- 48 kHz の既定条件では s45 と r30 ともに 88鍵 × 127速度で音量の逆転なし。今回の伝達の評価で読出し点の移動、壁の位置、マイク特性は同定できない。s45 と r30 を将来の組合せ確認用に残した。単独での採用は見送る。

## 再計算

リポジトリ直下で実行。スクリプトの出力先は新しい作業場所とし、[第3期](phase-3.md)の F1 開発・反復用 WAV を用意する。各パラメータで C++ を書き換える実験専用の生成器は隔離した tree/ にだけ使う。候補の単独パッチも測定表の trial_patches に収録した。

~~~powershell
$env:OPENBLAS_NUM_THREADS = 1
$d = "build-rd-earlyfdn"
New-Item -ItemType Directory "$d/tree" -Force
python -c "import json,pathlib; r=json.load(open('research/measurements/rd07/room-modes.json')); [pathlib.Path('build-rd-earlyfdn',n).write_text(s,encoding='utf8',newline='\n') for n,s in r['scripts'].items()]"
git archive --format=zip --output="$d/F1.zip" c7eb5db
Expand-Archive "$d/F1.zip" "$d/tree"
cmake -S "$d/tree" -B "$d/obj" -A x64
python "$d/search.py"
python "$d/build.py"
python "$d/trial.py" test,dev,redev base house walsh short same port port48 port75 port95
python "$d/spin.py"
python "$d/next.py"
python "$d/quick.py"
python "$d/trial.py" test,dev,redev r45 r30 f60 s45 r10 f10 s10 s60
python "$d/trial.py" mapsdev r30 s45 f60
python "$d/trial.py" mapscheck,check r30 s45
python "$d/review.py"
python "$d/locked.py"
foreach ($v in 'r30','s45') {
  $env:R18_NET = $v
  & "$d/obj/Release/dynamics.exe" > "$d/$v-dynamics.log"
  foreach ($split in 'dev','holdout') {
    python research/tools/ensemble.py out/rd07/impact17.exe "$d/obj/Release/atelier.exe" --split $split --out "$d/$v-pcd$split.json"
  }
  python research/tools/pedal_study.py --baseline out/rd07/impact17.exe --candidate "$d/obj/Release/atelier.exe" --reference build-grand/damp1 --out "$d/$v-aalto.json"
}
Remove-Item Env:R18_NET
python "$d/publish.py"
~~~
