# R62　加速する弱い連打と、等間隔で続く打音を分ける

**製品への採用は棄却。** H（0513a17）で同じ強さの指令を繰り返すと、弦は残振動を引き継ぐが、ハンマーの発射速度は毎回同じになる。前打からの加速時間を制限すると、既知の弱い加速連打では実録の強さに近づいた。しかし、一定速度の連打を均質に聞かせる原因を解消できた根拠がない。別の弱い連打で約5 dBの持続的な弱化と、極端な打鍵の回帰検査の失敗があり、既存の音響を維持する。

[仮説・資料と判定条件](plan.md)・[試作](return.patch)・[追加対照](ablation.md)・[集計と演奏別の誤差](../../measurements/repeat62/results.jsonl)。全てオフライン合成と波形解析。本人やAIによる聴取、実機の動作試験は行っていない。

## R62a　どこまで揃うか

[R48](../strike48/) の既知の MAPS ENSTDkCl 開発群に限定し、許可表とMIDI・波形のハッシュを確認。B2や未使用の音源は不使用。MIDIの強さは各連打の15打すべて同じ。演奏ごとに終盤6打を集計し、平均を取った。レベルは初打20〜160 msに対する各打5〜50 msの相対値。変動幅は6打の母標準偏差。相関は1.5 kHz以上、初打の26 msをひな型に前後23 msで左右合算の正規化相関が最大になる位置を探した6打の平均。表中は実録に対する誤差の絶対値、H → 試作。相関以外は dB。

|演奏|終盤のレベル|変動幅|相関|
|---|---:|---:|---:|
|弱打10|8.417 → 5.937|4.052 → 3.716|0.300 → 0.277|
|弱打の低SNR警告を除く9|7.624 → 5.483|4.343 → 3.984|0.245 → 0.220|
|中強打18|2.398 → 2.348|0.722 → 0.665|0.052 → 0.054|
|全28|4.548 → 3.630|1.911 → 1.755|0.141 → 0.133|

- 弱打はレベルで9件、変動幅・相関で8件ずつ改善。一次条件を通過した。一方、変動幅自体は実録5.313、H 1.380、試作1.860 dB。相関は実録0.599、H 0.889、試作0.860。実録に残る背景と、自動演奏で打弦に至らなかった可能性を除外できない。グランドで再現すべき差とは限らない。
- 全28のM1誤差は立上り7.424 → 7.287、打撃間3.452 → 3.058、包絡3.705 → 3.661、ERB 5.860 → 5.871 dB。中強打の包絡は2.819 → 2.851。強打9演奏は全長一致。音域別のレベルは鍵45未満6件2.827 → 2.625、45〜75の11件4.350 → 3.836、76以上11件5.685 → 3.972 dB。高域の相関誤差は0.188 → 0.189。強弱と踏み方は音域間で不均等。
- 連打28件の初めの1秒は左右の標本が一致。通常90、短打90、和音194は24 bit PCMの全ハッシュが一致。連打だけ再生成し、28組すべての出力ハッシュと各測定値、集計の一致を再確認した。

## R62b・c　反発の履歴は必要だったか

主比較後の追加検査。[初打の反発速度を保持](freeze.patch) した対照の弱打は5.942、3.710、0.277。中強打も合わせた28件のレベルは3.644 dB。前打ごとに反発速度を更新する寄与は小さく、加速を制限しただけでも結果をほぼ説明できる。

さらに[既知の連打28件と異なる10鍵](steady.py) で、各16打を100 msと175 ms間隔、各40 ms保持、無踏みで比較。下表は100 ms間隔の最後10打の平均レベルの変化と標準偏差。実録はなく、自然な変動量は分からない。

|MIDI速度|レベル変化 dB|標準偏差 dB|
|---|---:|---:|
|32|−5.568|0.031 → 0.052|
|47|−5.180|0.033 → 0.058|
|74|0.000|0.045 → 0.045|
|112|0.000|0.048 → 0.048|

初打を保って後続の弱打が小さくなる。繰り返しのばらつきは依然小さい。加速中のレベル傾斜と定常部のばらつきは別の現象で、R62aの変動幅は傾斜も含む。譜面の打鍵時刻と速度が均一なときに生じる音の印象を、反発速度の履歴だけでは説明できない。グランドの打鍵距離やレットオフを参考にした近似を、実測された打弦速度にさらに掛ける危険もある。

## 演奏、負荷、検査

- [別条件](controls.py) では全88鍵を個別に、また5鍵同時の2組に11打を与えた。44.1 kHz SSE2、48・96 kHz AVX2で初打一致、非有限値・無音窓なし。48 kHzの速度47の264窓で平均−4.436 dB、5鍵の連打20窓では絶対差最大5.593 dB。
- 同梱の《月光》第3楽章（1915年Durand版に基づく符号化）を設定変更なしで全曲合成。打鍵一覧6,532件一致。同音間隔260 ms以内の2,377打、左右の全音を含む5〜50 msで絶対差95%点0.020 dB、最大1.485 dB（102.772秒、鍵44、速度35）。他声部と残音を含むため単独の変化量とは異なる。
- Windows x64 MSVC 19.52 Release。fastaction 48 kHz、96フレーム、各4回、各回初打を除いた380回。8・24・88鍵の再打と直後の1ブロックの中央値は順に0.123 → 0.119、0.304 → 0.298、1.080 → 1.064 ms。CPUサイクル中央値は全て減少。88鍵の2 ms超は0 → 2。別作業もある端末のストレス試験で、実演の音切れは未評価。
- 試作の音源CTestは11/12。Hで通る [hammer](../../../tests/hammer.cpp) が試作で missed contact force saturation。96 kHzで32標本ごとに最大強度を重ねる過負荷入力で、打弦速度が制限され既存の950 Nの飽和検査に届かない。上限超過の報告ではない。検査の緩和は行わなかった。

## 再現

Hのエンジンと本実験を含む専用の作業ツリーで実施。研究環境、開発録音と旧集計のあるルートを $source とする。出力先とビルド先は未使用のものを使う。録音やMIDI原本は同梱しない。実験計画 bfe06ed、測定対象 975f663 の差分、分析 74d0748・a2ab9c4・68b0765。初回の対照検査は notes の呼び出しで失敗し、a2ab9c4で修正。測定用ファイルは版ごとのハッシュで区別する。

~~~powershell
$source = (Resolve-Path ../../..).Path
$py = "$source/artifacts/research-env/Scripts/python.exe"
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$here = 'research/experiments/repeat62'
$out = 'artifacts/check62'
New-Item -ItemType Directory $out
foreach ($id in 'base','return','freeze') {
    if ($id -ne 'base') { git apply --unidiff-zero "$here/$id.patch" }
    cmake -S . -B "build-$id" -DATELIER_BUILD_SHARED=ON -DATELIER_BUILD_BENCHMARKS=ON -DBUILD_TESTING=ON
    cmake --build "build-$id" --config Release --target atelier_engine fastaction atelier -j 3
    if ($id -eq 'return') {
        cmake --build build-return --config Release --target model_test components_test radiation_test coupling_test hammer_test sustain_test stereo_test room_test expression_test dynamics simd_test -j 4
        ctest --test-dir build-return -C Release -j 3 -R '^(model|components|radiation|coupling|hammer|sustain|stereo|stereo_hall|room|expression|dynamics|simd)$' --output-on-failure
    }
}
git apply -R --unidiff-zero "$here/freeze.patch"
git apply -R --unidiff-zero "$here/return.patch"
& $py -X utf8 -B -m research.experiments.repeat62.panel $source $out
& $py -X utf8 -B -m research.experiments.repeat62.controls $out
& $py -X utf8 -B -m research.experiments.repeat62.steady $out --ablate $source
& $py -X utf8 -B -m research.experiments.repeat62.steady "$out/steady"
~~~

出力の base.wav と return.wav は《月光》全曲。steady の k58-v32、k77-v47 が弱打、k70-v74 は同一対照。各組に共通のゲインを使用。記録の最初の4行は panel・controls・ablation・steady の要約で、残り28行は連打ごとの誤差。panel と ablation の誤差列は順にH、介入、改善件数、悪化件数。rho と sd は実録、H、介入の順で値そのもの。
