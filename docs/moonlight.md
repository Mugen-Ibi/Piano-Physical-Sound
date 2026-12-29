# ベートーヴェン《月光》第3楽章　Presto agitato

## 低音から組み立てる演奏　0.7

**演奏に沿って見る**　`examples/moonlight-iii.piano` を開いて `F9` → `Enter`。全曲の28場面で、動きを追う鍵やグラフが切り替わる。伴奏の音型を比べるなら、`Tab` から「第2主題」と「反復　第2主題」を選ぶ。後者では左手の打弦力を比べられる。[操作ガイド](guide/windows.md#曲の構成と見どころ)

[同梱譜面](../examples/moonlight-iii.piano)の演奏時間は **6分50.572秒**、余韻を含む録音は **6分54.572秒**。冒頭の右手が上がる間に、左手がどこまで下がっていくかを聴いてほしい。同じ音形の反復で低音を前へ出し、展開部では左手が旋律を引き受ける。最後の Adagio で音楽が止まるのも低音の動きによる。

| 録音の位置 | 原譜の小節 | 聴きどころ |
|---|---:|---|
| 0:00、1:35 | 1、65 → 2 | 最初の上昇は二打目の和音をぐっと引く。反復では左手も前へ走り、二打目の重みを戻す。 |
| 0:29、1:12 | 21、49 | 付点の後の短い音まで歌い、反復和音の中で動く声部に重みを渡す。 |
| 2:03、2:45 | 21、49 の反復 | 今度は左手を近くに。和音を早めに離し、短い反動で次の強奏へ向かう。 |
| 3:23 | 76 | 左手の長い旋律。3:29 のト音を強く打ち、すぐに弱めて右手とすれ違う。 |
| 3:52、4:07 | 95、103 | トレモロから静止へ。再現部では冒頭の低音を一段深く取る。 |
| 5:37、6:18 | 164、188 | 減七和音を上って引き返し、カデンツァのトリルを一度遠くしてから下降する。 |
| 6:25、6:33 | 189、191 | Adagio の二つ目の低音を抑え、沈黙を通って冒頭のテンポに戻る。 |
| 6:42 | 197 | 両手の下降から最後の二和音まで。二打目の最低音を少し深く、長く残す。 |

全 6,532 音の音高、記譜位置と音価、声部、左右の手を従来版から継承。全 1,068 拍のうち 1,041 拍の速度を変え、打鍵の強さ、手の間合い、離鍵の順とペダルを改めた。[演奏の設計・試演・再現手順](../research/experiments/recital07/concert.md)と[小節別の比較](../research/measurements/recital07/concert.csv)に詳細がある。位置は通常の全曲 WAV の曲頭から数える。再生中に `F4` で鍵盤の奥を開き、左手の弦をクリックすれば1鍵の動きを追える。

## 0.6.0 の演奏と比較資料

以下の時間、打鍵の統計と比較手順は 0.6.0 の記録。原典と装飾の扱いは今回も共通。

ピアノソナタ第14番 嬰ハ短調 Op.27 No.2。Atelier 0.6.0 の演奏は **7分06.505秒**。書き出しの余韻を含めて **7分10.505秒**。提示部を反復する。

[全曲 WAV](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.6.0/moonlight-iii.wav) ・ [ホールでの響き](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.6.0/moonlight-iii-hall.wav) ・ [11か所の聴き比べ](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.6.0/moonlight-iii-comparison.wav) ・ [演奏データ](https://github.com/Mugen-Ibi/Piano-Physical-Sound/blob/v0.6.0/examples/moonlight-iii.piano) ・ [MIDI](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.6.0/moonlight-iii.mid)

[Windows 版](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.6.0)の Piano.exe で「楽曲を開く」から `examples/moonlight-iii.piano` を選び、Enter で再生する。標準録音は音色設定・強弱幅・残響の初期値を使用。ホール版は残響だけを 155% に変更した。録音は ZIP の `Atelier/Recordings` にも収録。Atelier フォルダーで次のコマンドを実行してもよい。

~~~powershell
.\Piano.exe --play .\examples\moonlight-iii.piano
~~~

## 聴きどころ

冒頭、上昇のたびに強拍を待ちきれず、二つ目の和音でふっと力を抜く。この短い呼吸を、左手に歌が渡る展開部、再現直前の静けさ、コーダの長い下降へと次第に引き延ばした。最後の二つの和音に至って初めて、二つ目にも重みが残る。

| 全曲 WAV | 原譜 | 演奏のねらい |
|---|---|---|
| 0:00 | 1–20 | 最初の低音を聴いてから指を加速させる。頂点の sf は短く、上に向けて和音を開く。9–13小節で左手の歩みを切らず、14小節で初めて大きく間を取る。 |
| 0:31 | 21–42 | 嬰ト短調の第2主題。装飾の時間を長い旋律音から取り、次の半音に向かう。トリルの下で親指を残し、33・37小節では ff の響きの中から p を立ち上げる。 |
| 1:06 | 43–64 | 和音の内声から指を離す。49・51小節から始まる二つの高まりは、初めの一つを控えて二度目に深く踏み込む。結尾主題で低声に耳を移す。 |
| 1:40 | 65 → 2–64 | 戻りの上昇は小節線を越えて前へ。第2主題の入りは少し広く、反復和音は軽く。結尾の低音に次の転調の力を持たせた。 |
| 3:18 | 66–87 | 第2括弧の嬰ハ長三和音から嬰ヘ短調を経て **3:34 に左手が歌い出す**。右手には動きを残す。80小節から歌の幅を広げ、84小節から低音の sf に重心を移す。 |
| 3:52 | 88–102 | 属音のトレモロを遠ざける。95小節からの前打音を少しずつ浮かせ、最後の pp で再現のために息を止める。 |
| 4:18 | 103–159 | 低音の fp からすぐに弱くする。第2主題が主調に戻ったところでは一段近い声で歌い、129小節のニ長三和音で遮る。反復和音の最後は内声の反応を聞かせる。 |
| 5:47 | 160–177 | 減七和音を両手で受け渡し、二つのフェルマータの後で力を解く。6:02 の低声の歌を 6:09 から右手のオクターヴが引き取る。 |
| 6:18 | 178–187 | 180小節のナポリの六を経て、182小節では低音を軸にまだ余力を残す。184–185小節の半音階に向けて明るさを増し、トリル直前で幅を取る。 |
| 6:34 | 188 | 最初の A から B へ、さらに A へと重みを移す。トリルがほどけると下降の小音符が走り出し、最後の3音で一音ずつ間を広げる。 |
| 6:42 | 189–190 | Adagio の G は低音から、次の G♯ は上から触れる。後の一つを静かにし、約6.69秒の間に二度、音色の移り変わりを聴く。 |
| 6:48 | 191–201 | Tempo I の一拍目は近く、小さく。6:58 から両手が一緒に加速し、200小節の休符で切る。最後は鍵を離してからペダルを戻す。 |

## 比較音源

各行を **旧版 → 音源だけ更新 → 音源と演奏を更新** の順で聴ける。旧版は 0.5.0、音源のみの列は旧版の演奏データを 0.6.0 で合成した音。いずれも全曲の連続レンダリングから取り出し、短いフェードと無音を加えた。音量をそろえていないので、強さの違いも含めて比較できる。

| 原譜 | 旧版 | 音源のみ | 最終稿 | 比較の手掛かり |
|---|---:|---:|---:|---|
| 1–4 | 0:00 | 0:06.5 | 0:13.1 | 上昇の粒と和音の返し |
| 9–13 | 0:20.1 | 0:28.1 | 0:36.0 | 低声の方向、休符の切れ |
| 21–24 | 0:44.7 | 0:51.5 | 0:58.3 | 装飾の着地と伴奏の距離 |
| 49–52 | 1:05.8 | 1:12.2 | 1:18.6 | 二つの強奏への段取り |
| 76–79 | 1:25.8 | 1:32.5 | 1:39.2 | 左手が歌う間の右手の粒 |
| 95–100 | 1:46.6 | 1:56.5 | 2:06.4 | 弱音で動く内声 |
| 164–167 | 2:17.3 | 2:27.7 | 2:38.2 | 駆け上がった後に響きを切る位置 |
| 182–185 | 2:48.3 | 2:55.1 | 3:01.8 | 強奏の硬さと頂点の位置 |
| 188 | 3:09.2 | 3:15.9 | 3:22.5 | トリルの山から下降への連続性 |
| 189–190 | 3:30.8 | 3:39.5 | 3:48.3 | 低音の中のうなりと倍音の残り方 |
| 197–201 | 3:56.0 | 4:05.7 | 4:15.4 | 低音と和音の切れ際。余韻の続きは全曲版に収録 |

## 譜面の扱い

- 演奏データの入力には Craig Stuart Sapp が符号化した [Durand 版の Humdrum データ](https://github.com/craigsapp/beethoven-piano-sonatas/blob/2d6627b8a2b085145b2be48e640fbb993771542b/kern/sonata14-3.krn) を使った。Paul Dukas 校訂、1915年、版番号 9327/9328。[印刷譜](https://github.com/craigsapp/beethoven-piano-sonatas/blob/2d6627b8a2b085145b2be48e640fbb993771542b/reference-edition/sonata14-3.pdf) と、ロチェスター大学所蔵の [Gio. Cappi 初版、版番号879](https://sibleydigitalscores.lib.rochester.edu/s/sibley-digital-scores/item/470179) の[画像](https://sibleydigitalscores.lib.rochester.edu/files/original/470179/39087013630183.score.pdf)で、音の相違、反復、ペダル、装飾の要所を確認した。
- 独立した機械照合には Berners 1908年版をもとにした [Noctave 版 MusicXML](https://noctavepiano.com/en/sheet-music/beethoven-sonate-op27-2-3/)（[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)）を使用。原入力は [Stewart Holmes / Mutopia Project #276](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=276)（[CC BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/)）。生成器はこのファイルを読み込まない。
- 終盤の異同は [Seymour Bernstein の楽譜](https://tonebase-piano-client.s3.us-east-2.amazonaws.com/enrichment/editions/beethoven_-_moonlight_sonata_-_seymour_bernstein_-_tonebase_piano_edition.pdf#page=22) も参照した。形式と和声の確認には [楽章の分析](https://tonic-chord.com/beethoven-piano-sonata-no-14-in-c-minor-analysis/) と [DCML の音符・和声資料](https://github.com/DCMLab/beethoven_piano_sonatas) を参照。後者の出典は Hentschel ほか [2024](https://doi.org/10.18061/emr.v18i1.8903)・[2025](https://doi.org/10.1038/s41597-025-04976-z)。各資料のファイルは同梱していない。

**演奏順は第1〜65小節 → 第2〜64小節 → 第66〜201小節。** 第1括弧の第65小節が次の上昇の起点になる。演奏上は264小節。第188小節のカデンツァを、トリル4拍、速い27音で9拍、最後の3音で3拍の計16拍に展開したので、Atelier の表示は267小節。第189小節はロールの255小節目に当たる。各小節の原譜番号はファイルの `# m.` コメントで検索できる。異名同音は鍵盤上で同じ音にまとめた。

| 原譜 | 今回採った読み |
|---|---|
| 53・82 | 第53小節第2拍に G♯5 を補った。第82小節第4拍右手は Durand 系の G♮4 と異なり、初版・Berners 系に従って F♯4 とした。 |
| 96・98・100 | 前打音からつながる F♯4 は一度だけ打鍵。第100小節の左手は後半2拍で G♯ のオクターヴを A1・A2 に移す。 |
| 103 | Berners 系の fp は冒頭から16分音符一つ後に置かれている。ここでは低音 C♯2 を強く弾き、右手最初の G♯2 をすぐ弱くする。 |
| 160・164–167 | 第160小節第3拍の二つ目の16分音符は A3。減七和音の重複する符頭は実際の打鍵を一つにまとめ、長い側の記譜音価を残した。 |
| 183・188 | 第183小節の高音2か所を A♯5 とした。カデンツァ冒頭の G♯5、F♯5、E5 に続く D♯5 を補った。 |

## 打鍵とペダル

[生成器](../research/tools/moonlight.py)は各音の記譜上の位置・長さと、実際の打鍵・離鍵を分けて扱う。同じ音型でも、和声、何度目の出現か、どの声部が次の音を引き取るかによって動かす。乱数を加えていない。

- **声部**　第2小節第4拍では低音82を拍の5 ms前に置き、内声71〜74は低い方から重ね、最上声95を拍の7.8 ms後に弾く。次の最上声は76。終止では逆に、最後の和音の最低音を102から106へ重くした。全曲のベロシティは20〜110。
- **時間**　四分音符換算で毎分47〜245拍、テンポ指定は1,045件。自由なカデンツァの小音符も含む。第188小節のトリル35音には、間隔と強さの二つの列を与え、両者の頂点をずらした。最後は保持を短くして下降へつなぐ。同鍵の再打鍵前には約21 ms以上の間隔を取った。
- **右ペダル**　[ダンパーが動く時間と中間位置での減衰](releases/expression.md)を見込む。上昇は指でつなぎ、最初の二つの和音は 0 → 98 → 69 → 79 → 36 → 0 と踏み直す。低音に旋律が移ってからは浅く刻む。Adagio では指で低音を保ち、余韻を聴かせながら次の低音の前に戻す。CC64 は0〜106の107段階、64以上の時間は旧稿28.36%から22.00%へ。64未満でも響きは変わる。
- **ソフトペダル**　CC67 は0〜62の63段階。反復や再現で歌の距離を変え、再現直前の pp と二つの低いオクターヴの音色を分けた。原譜の con sordino はダンパーの指示として扱い、ソフトの深さは演奏上の判断とした。CC66 は使っていない。

## 譜面と再生の確認

[別版との照合結果](../research/measurements/moonlight-iii-audit.json)では、タイ結合後の通常音6,376打鍵で音高・開始位置・記譜音価が一致した。時刻は四分音符の10万分の1まで照合。[照合プログラム](../tests/moonlight_audit.py)は別版の反復を独立に展開し、前打音など28組58音の音順とトリル10組98音の区間・交替・後打音も検査した。後打音18音はトリルの中に収めた。全6,532音で相違0件。旧稿とも全発音の記譜位置・音高・音価が同じである。

強弱記号130か所で、その時点の通常音の最大ベロシティの中央値は pp 43、p 59.5、f 95.5、ff 100、sf 100、fp 90。第103小節の fp は上記の版の差に注意。スタッカート付きの8分音符1,056音の押鍵率の中央値は45%、ほかの8分音符1,275音は56%。全スラー・ヘアピンの解釈や装飾の回数には判断の余地がある。初版との目視照合は異同と解釈の要所に限った。

[全曲解析](../research/measurements/moonlight-iii.json)で警告0、同時押鍵最大10。左右各5音まで、最大の開きは左12半音、右14半音。ロールの最短押鍵は43.05 ms。演奏家による実際の運指の検証はしていない。MIDI 往復で打鍵・離鍵・ペダル38,630イベントの順序と値が一致し、時刻差は最大0.112 ms。原譜番号や声部名、ペダルの曲線を編集する場合は .piano を使う。

[音源と演奏を分けた比較・改訂過程・試聴と再生試験・残る課題](releases/validation-0.6.md)に詳しい結果をまとめた。試聴はAIが全曲を区切って行った。人の通し試聴やピアニストによる審査は行っていない。初回の演奏データの制作過程は[旧版の記録](https://github.com/Mugen-Ibi/Piano-Physical-Sound/blob/v0.5.0/docs/moonlight.md)を参照。

## 再現手順

再生用ファイルは単独で動作する。再生成と譜面照合にだけ Python 3.10 以上と外部の譜面が必要。以下は配布フォルダーで PowerShell を使う場合。ソースツリーでは `.\atelier.exe` を `.\build\Release\atelier.exe` に読み替える。保存先は未使用の名前を選ぶ。

~~~powershell
Invoke-WebRequest 'https://raw.githubusercontent.com/craigsapp/beethoven-piano-sonatas/2d6627b8a2b085145b2be48e640fbb993771542b/kern/sonata14-3.krn' -OutFile sonata14-3.krn
Invoke-WebRequest 'https://noctavepiano.com/partitions/beethoven-sonate-op27-2-3/beethoven-sonate-op27-2-3.mxl' -OutFile reference.mxl
python research/tools/moonlight.py sonata14-3.krn rebuilt.piano
Get-FileHash examples/moonlight-iii.piano,rebuilt.piano
python tests/moonlight_audit.py rebuilt.piano --mxl reference.mxl --exe .\atelier.exe
.\atelier.exe analyze rebuilt.piano
.\atelier.exe render rebuilt.piano rebuilt.wav
.\atelier.exe render rebuilt.piano hall.wav --room 155
.\atelier.exe midi rebuilt.piano rebuilt.mid
~~~

入力ファイルはそれぞれ SHA-256 で照合する。照合用の版が将来差し替わった場合は同じファイルが必要になる。開発ツリーでは [ビルド手順](../README.md) に従って CTest を実行すれば、外部譜面なしでも全曲の合成と MIDI 往復を再検証できる。
