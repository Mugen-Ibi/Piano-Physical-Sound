# 《月光》第3楽章　歌をつなぐ初回、低音が押し進める反復

[全曲の譜面](../../../examples/moonlight-iii.piano)・[聴きどころ](../../../docs/moonlight.md)・[264小節の照合](../../measurements/recital07/concert.csv)・[4条件の検査](../../measurements/recital07/concert.json)・[盲検の経過](../listening07/README.md)

## 何を残したか

[第1案](README.md)は、右手が上がるたびに左手の低音が下がっていく動きを追い、展開部の歌と再現直前の沈黙へつなぐ。これを全曲の時間の骨格にした。最初の提示部では[第2案](second.md)の指の運びを使う。第21小節では伴奏を軽くして高いロ音の先まで歌わせ、第49小節からは細かい八分音符が小節線で途切れないように、動く内声を支える指を残す。

2回目の提示部では第1案の短い切り方を取り戻す。2:03では伴奏がより近く聞こえ、2:45からの和音が短く跳ねて次の強奏へ転がる。展開部で低音が自ら旋律を弾くときに、主役が突然交代したように聞こえないことを狙った。第80小節のトからニへは、短く切れたあとに次の音が飛び出さないようペダルを細かく動かす。第103小節は冒頭より低い重心に戻しつつ、その後の上昇に強さを譲る。第144小節は上声を長くして、提示部で聞こえた内声が再び上を向く。最後の Adagio は二度目の低音で力を抜き、コーダの推進力を一度解く。

[生成処理](second.py)は同じ時計で全曲を組み立て、手や鍵の移動をまたいで音の長さを制限する。音声は曲頭から連続合成。各小節がどの案を継承したかも[検証処理](concert.py)で照合する。1915年 Durand 版の入力からの記譜位置、音高、音価、手、声部を維持した。beta.1 と比べて打鍵強度6,175音、打鍵のずれ6,298音、ゲート6,052音、速度1,041拍を変更。第1案との打鍵時刻と鍵は6,532音すべて同じ。両手各最大5指、同時の開きは左12・右14半音、同鍵で直前の離鍵から次の打鍵までは最短25 ms。移動時間と指の検査は実演の証明ではない。

## 初期設定の全曲

旧音源は beta.1、改良音源は 101edb3 の J。録音は48 kHz、24 bitステレオ、余韻4秒を含む。音量調整なし。第184〜185小節と第101〜102小節の差は K 加重、Adagio は第190小節の打撃から第189小節の打撃を引いた値。

|条件|音源／演奏|全長 秒|ピーク dBFS|全体 RMS dBFS|強弱差 dB|Adagio dB|
|---|---|---:|---:|---:|---:|---:|
|A|旧／旧|430.505|−4.28|−29.54|20.03|+0.79|
|B|J／旧|430.505|−6.25|−29.87|19.81|+0.79|
|C|旧／新|414.572|−6.11|−30.17|23.41|−3.19|
|D|J／新|414.572|−6.19|−30.48|23.15|−3.19|

Adagio で力を抜く変化は演奏に由来する。第188小節での音源変更の影響は旧演奏で −0.88 dB、新演奏で −0.66 dB。第21小節のロを単独で省いて合成した対照との波形差は、対照自身に対して C で +6.36、D で +6.13 dB。第103小節の最初の嬰トでは両者 −8.83 dB。いずれも打鍵後5〜80 ms。共鳴を含むので、声部だけのレベルや知覚量と同一視しない。新演奏の MIDI 32,897イベントの種類・値・順序は一致、時刻誤差は0.097 ms未満。原譜の独立照合で相違0件。

D は冒頭から最後の余韻まで11.5秒以下に分けて直接試聴した（24 kHzモノラル）。冒頭は右手の上昇に対する和音の強弱、3:23の左手、4:05前後の沈黙、6:25からの低音が追いやすい。演奏者本人や人による試聴ではない。3:23の左手にははじいたような立ち上がりが残る。5:37の減七の連続は低音が重なり、6:15の半音階は音程が連続的に滑るように聞こえる。該当箇所は B と D を48 kHzステレオでも比較し、両方で確認した。

さらに第164・166小節の低い分散和音で内声を早めに離しペダルを浅くする案、第186〜187小節で黒鍵から白鍵へ移る指に応じて音の切り方を変える案を同じ J で全曲合成した。3区間を音量を合わせて順不同で比較。作成側には内声が少し明瞭に感じられたが、別の評価者は第166小節で元の滑らかさを選び、ほかは保留。半音階の響きも解消せず、この2案は採用しなかった。

## 再現

[原典と入力ファイル](../../../docs/moonlight.md)、beta.1 の Windows 版と、101edb3 の verify ビルドを用意する。事前の出力を上書きしないよう、新しいフォルダーを指定する。検査用に2音を省いた C.wav と D.wav は report の中だけに書く。配布や試聴ではその親にある同名の全曲を使用する。

~~~powershell
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$beta = 'dist/0.7.0-beta.1/Atelier'
$exe = 'build-verify/Release/atelier.exe'
$kern = 'out/luna/score-fresh/sonata14-3.krn'
$mxl = 'out/luna/score-fresh/reference.mxl'
$r = 'artifacts/recital-proof'
New-Item -ItemType Directory -Path $r
python -B -m research.experiments.recital07.play $kern "$r/first.piano"
python -B -m research.experiments.recital07.second $kern "$r/concert.piano" --concert
foreach ($id in 'A','B','C','D') {
    $cli = if ($id -in 'A','C') { "$beta/atelier.exe" } else { $exe }
    $score = if ($id -in 'A','B') { "$beta/examples/moonlight-iii.piano" } else { "$r/concert.piano" }
    & $cli render $score "$r/$id.wav"
    & $cli midi $score "$r/$id.mid"
}
python -B -m research.experiments.recital07.concert $kern $mxl $beta $exe $r "$r/report" --control
~~~

`comparison.wav` は11か所を A → D、`factorial.wav` は同じ順に A → B → C → D で並べたもの。[測定値](../../measurements/recital07/concert.json)の末尾に各場面の開始秒と照合用ハッシュがある。前の節から続く響きを保ち、抜粋両端の短いフェード以外に音量を変更していない。
