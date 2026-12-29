# R32　音域別の音圧補正を3曲線から1曲線にまとめる

**採用は対数補間 log。4鍵の個別補正を残した。** 27個の節値を9個に減らせる点が理由。実録音との全体的な差が解消したという証拠はない。今回の比較で前の構造変更に音響的な利得を帰属させない。

[事前計画](trim-plan.md)・[開発段階と選択](../../research/measurements/rd07/r32-dev.json)・[反復用、係数と他の奏法](../../research/measurements/rd07/r32-review.json)・[独立再計算](trim-independent.md)・[独立の数値](../../research/measurements/rd07/r32-independent.json)。出発点 aaebd9c をすべての対照に使った。開発・反復・統合用はすべて既知の録音。B2 は不使用。

## 仮説と実装

音圧倍率 A、補正倍率 M、整音 V dB をオクターブごとに別々に線形補間してから掛け合わせていた。MIDI 21 から12半音間隔の旧設計の節に対し、次式を[一度だけ計算](../../research/experiments/trim.py)した。最後の節は鍵盤外の117にあり、最高音までの傾きに関与する。

~~~text
L_i = log2(A_i M_i 2^(V_i / 6.0206))
level(k) = 2^((1−t)L_i + t L_(i+1))
t = (k−21)/12 − i
~~~

旧式の実数値の節を保ち、節間を音圧の対数で補間する。丸めは完全一致しない。4鍵と低音の局所補正、中央・両端の補正はそのまま。初期化でのみ計算し、フレームごとの指数関数を追加しない。経験的な値を物理定数に分類し直していない。[実装](../../engine/parameters/regulation.h)から[放射への伝達](../../engine/parameters/projection.h)や縦振動にも影響するため、出力段のレベルを合わせれば除去できるという仮定も置いていない。

- noM は108鍵で +9.026 dB、noV は同じ鍵で −9.600 dB の係数変化。両者がかなり相殺し、どちらかだけを消すと開発2楽器で音量誤差が増えた。noMV でも Iowa +0.711、Plath +1.820 dB。
- simple は積を線形に補間した。全鍵の倍率差の絶対値は simple が平均0.066 dB、log が0.092 dB。開発2機種の音量 MAE 変化を等重みで平均すると simple −0.00117、log −0.00437 dB。事前規則に従って log を選んだ。合成音に近い方を事後に選び直さなかった。
- smooth では4鍵以外の単音は対照と完全一致。B1 で4鍵40件の音量 MAE は +0.534 dB、いずれかが入る隣接3鍵80組の誤差は +0.827 dB。反復用 Iowa 3鍵8件 +0.596、Plath 1鍵1件 +1.338 dB。C5 は該当なし。4鍵を一緒に省く案を棄却した。各鍵に対する現在の補正の最適性は証明していない。

## 反復用の全件

単位は dB。対照の音量差の中央値を各資料で一つだけ決め、条件間で共通に引いた。右の2列は処置後の絶対誤差から対照の絶対誤差を引いた値。ERB は最初の5窓の平均、後期は850〜1,050 ms。録音同士の相対音量に共通の物理校正はない。

| 楽器 | 件数 | 音量 MAE 対照 → log | ERB 変化 | 後期変化 |
|---|---:|---:|---:|---:|
| BiVib B1 | 880 | 3.72399 → 3.70205 | −0.00135 | +0.00155 |
| Iowa | 145 | 3.53033 → 3.50014 | −0.00497 | +0.00017 |
| C5 | 24 | 4.20660 → 4.19570 | −0.00135 | −0.00021 |
| Plath | 29 | 2.11220 → 2.15210 | +0.00264 | −0.00092 |

計画の上限は機種全体と20鍵以上ある音域の双方で超過しなかった。B1 の強弱幅の誤差は 10.210 → 10.203 dB。鍵93〜104を除くと全体の音量の改善は0.0024 dBしかない。最小速度12で +0.046 dB。Iowa と Plath の併合表は開発群と検証群で別々に引いた中央値をそのまま平均していない。各機種全体で中央値から計算し直した探索的な表である。

## 多声・連打・発音後の変化

- MAPS の反復検証399件で普通打鍵の離鍵後320〜450 ms の MAE は −0.052 dB、同音連打のスペクトルは −0.003 dB。一方、和音205件の包絡は +0.00614 dB。背景を10 dB以上超えた109件で離鍵後860〜1,010 ms の誤差は +0.03963 dB、開発108件でも +0.02648 dB。後期の不足は次の物理実験で再確認する。
- Aalto のペダル対で速度76を仮定。110〜1,110 ms の部分音外のペダル効果 MAE は開発6鍵 +0.01183 dB、反復3鍵 +0.00300 dB。反復の無踏み −0.00729、全踏み +0.00681 dB。すべての対象が93鍵以下で、高音端への外挿はできない。
- PCD の反復5区間では時間周波数の誤差 −0.00433 dB、包絡 −0.00230 dB、高域 +0.01557 dB。開発5区間で包絡は各区間とも悪化し、平均 +0.00544 dB。実演の音価やベロシティを計測したものとは異なる。

## 実装側の試聴

音源名を知る実装担当が24 kHz モノの作業用信号を直接聴いた。強弱の異なる鍵100、96〜102の短い打鍵、60・72・88・100の同時打鍵を含む4.8秒を同じ表示ゲインで比較した。log では鋭いアタックとその後の細い響きが残り、はっきりした音色改善を聴き分けられなかった。係数が最も動く鍵100では最大 −0.490 dB、音源全体の最初の2打で測った区間 RMS の差は −0.434、−0.409 dB。

さらに開発群の Plath 鍵99、Iowa 鍵96の中・強打と log を比較。Iowa では合成の硬い立ち上がりと直後の急な減衰が目立った。基準20〜200 ms に対する220〜400 ms の相対音量は鍵96強打で Iowa −7.2、合成 −17.4 dB。別の Plath 鍵96では実測 −23.1、合成 −16.6 dB。機種、録音と演奏条件の差が大きく、一律に高音の持続を延ばす方針にはしない。これらは聴取仮説であり、独立評価やブラインド試験には一切数えない。

## 統合後の照合 R32-U

87ddf3e の音源に log だけを適用した。[測定記録](../../research/measurements/rd07/r32-integration.json)と[全鍵の基準](../../research/measurements/rd07/r32-grid.json)、[76条件とデモの基準](../../research/measurements/rd07/r32-signal.json)を分けて保存した。A0 と A06 の従来基準は変更しない。

- Windows x64 Release の本体と選考時の DLL は、2 種の SIMD、4 標本化周波数、7 ブロック長、88 鍵の 4,928 バッファー、68,080,320 フレームの各群で float32 のハッシュが一致。製品 CLI の開発用 MAPS 402件と候補 DLL の PCM24 経路も WAV のハッシュ、特性値がすべて一致した。
- A0 と比べ 76条件のうち12件は生信号が一致。9曲は入力・MIDI が全て一致し、WAV は全て変化した。デモを48 kHz、24 bit ステレオで38,141,103フレーム再生成した。全鍵では A06 から56群全てのハッシュが変化した。これが意図した音響変更を含む次の比較基準となる。演算時間はこの回の採否には使わない。
- [係数の抽出](../architecture/parameters.md)では88鍵中84鍵で trim が変わり、部分音4,191行では pickup が3,905行、side が3,892行変わった。それ以外の列と打鍵の100,584行は全て一致。出力試験中の C++ new は捕捉範囲で0回。MSVC の CTest 24件、Ubuntu 20件、Python 239件が通った。
- ローカル保管場所は `artifacts/architecture/u32/main-signal` と `artifacts/experiments/R32-*`。25実験それぞれの decision.json に対照、採用または棄却とその理由を記録した。独立評価用データには使わない。

## 再現方法

[研究環境](../architecture/research.md)の準備後、同じ名称の実験がない作業用複製で実行する。各コマンドは成功を確認して進む。事前計画確定後の開発結果は [7e64cb2 の記録](../../research/measurements/rd07/r32-dev.json)に固定した。二次資料を開く前に開発結果と選択名を再照合する。以下は Windows x64 の PowerShell。Python は研究用の仮想環境を使う。

~~~powershell
$r = 'artifacts/rd07/r32'
$v = "$r/variants"
python -m research.experiments.trim $v
foreach ($name in 'base','noM','noV','noMV','smooth','simple','log') {
  python -m research.study run "R32-field-dev-$name" field dev "$v/$name"
  python -m research.parameters.probe "$v/$name" "$r/probe/$name"
}
python -m research.experiments.trim_metrics development "$r/development.json"
~~~

選択は log。処置の内容、対象数、評価関数、数値と結論の一致を確認した複製に限って次へ進む。

~~~powershell
foreach ($name in 'base','log','smooth') {
  foreach ($s in 'check','b1') {
    python -m research.study run "R32-field-$s-$name" field $s "$v/$name"
  }
}
foreach ($phase in 'validation','combined') {
  python -m research.experiments.trim_metrics $phase "$r/$phase.json"
}
foreach ($s in 'dev','check') {
  foreach ($name in 'base','log') {
    python -m research.study run "R32-$name-ensemble-$s" ensemble $s "$v/$name"
    foreach ($study in 'paired','maps') {
      python -m research.study run "R32-$study-$s-$name" $study $s "$v/$name"
    }
  }
  foreach ($study in 'paired','maps') {
    python -m research.compare "R32-$study-$s-base" "R32-$study-$s-log" "$r/$study-$s-cmp.json"
  }
}
~~~

原本の再監査は `python -m research.experiments.trim_review "$r/probe" "$r/review.json"` で行う。結果ファイルには未使用のパスを指定する。この検査は処置に加え、実行ごとに変わるバイナリや時間を含む記録のハッシュも固定するため、新規ビルドの再現判定には使えない。

## 複製での検証

`research.study run` と `research.compare`、`trim_metrics` は `--root "$r/runs"` を付けると原本の台帳から分けて同名で実行できる。試聴に用いた打鍵、2種類の強さ、同時打鍵とペダルを [trim_listen](../../research/experiments/trim_listen.py) に保存。再生成は `python -m research.experiments.trim_listen $v "$r/gesture"`。元の24 bit変換とディザーを適用し、冒頭4.8秒の48 kHzステレオを float の WAV に保存する。検算値には試聴時の再生音量を掛けない。

Windows の同一経路で [25試行](../../research/measurements/rd07/r32-runs.json) を照合する場合は `python -m research.reproduce confirm research/measurements/rd07/r32-runs.json "$r/replica.json" --root "$r/runs"`。原本は5,685件分の WAV ハッシュを対象とする。同一打鍵を処置ごとに再利用しており、独立した試料数とは異なる。上記の [試聴区間](../../research/measurements/rd07/r32-gesture.json) は再実装後に再生成し、base と log の両ファイルを元の WAV とバイト照合済み。

別の出力先に再生成した[再現記録](../../research/measurements/rd07/r32-replica.json)でも、25試行の5,685件すべてで各 WAV の SHA-256 が一致した。既に開発に使用した入力の再現であり、新しい楽器への汎化は未検証。[MAPS での予備聴取](listen-maps.md)では、R32 も実録との違いを聴き分けられる条件が多い。
