# Atelier 再開メモ　2026-12-30

[文書一覧](README.md)・[製品のビルド](../README.md#ソースからビルド)・[研究用の配置と分析テスト](../research/README.md)・[配布手順](../distribution/README.md)

## 全体図の選択

R164　0.13.0の全体図ではダンパーが開き切ったとき、中心をクリックすると68個中29個で別の鍵になった。旧式の座標を計算した値で、1920 × 1080の整数画素に丸めると31個。開発版の [俯瞰図](../applications/desktop/overhead.h) は、交差弦を2層、支柱をその上に描き、最後に表示した頭部と弦の座標から鍵を選ぶ。[layout_test](../tests/layout_test.cpp) は7画面寸法で開度0、半開、全開、1鍵おきの全開を検査。全1,904点で選択が一致した。

[Model Dの写真](https://mac.kaist.ac.kr/~juhan/ctp431/2017/slides/01-intro.pdf#page=6)と[交差弦の図](https://patents.google.com/patent/US1703168A/en)を参照。低音と中音の上下関係を表し、弦数・ダンパーの範囲は音源に合わせた。駒や支柱の形と位置は画面用。奥の留めピンは1鍵1個にまとめ、手前の調律ピンは236本の弦に1個ずつ描く。

## 指の戻し方

[0.13.0 の配布と検証](releases/validation-0.13.md)。試奏は「指を離す速さ」を F9 → Enter。6秒付近の C4 の離鍵、10秒以降の4連打、14秒からペダルで支える場面を比較する。外部 MIDI の離鍵値は初期設定で無効、手弾きは N を押しながら離す。

[R152・155・159](../research/experiments/release152/README.md) で離鍵の速さを譜面・MIDI・手弾きに通し、F8 に全閉までの時間を追加した。例は [指を離す速さ](../examples/release.piano)。実鍵盤の出力特性は未確認。[R162](../research/experiments/rail162/README.md) で通常離鍵も同じレールの接触式にした。0.12 と全曲で同じ波形の検証点は c09581d まで。[R160](../research/experiments/cantabile160/README.md) の15音で離鍵の速さを変えた《月光》は試聴で共通の利点が出ず、採用を見送った。

## 音源の次の検討に向けて

[R161](../research/experiments/phase161/README.md) で941・997 Hzの位相関係を変えても、最高域の打音の硬さは解決しなかった。弱打で時間重心の誤差が増えたため、ピーク位置や谷の深さだけで選ばない。0.13.0の配布物11点を再取得し、タグ、SHA-256、ZIPのCRC、同梱の演奏との一致を確認した。

[調律の比較](../research/experiments/octave147/README.md)と[打撃の共鳴対](../research/experiments/impact154/README.md)の試作差分は、それぞれ `0ed47ff` に単独で適用する。第2部分音の単音残差を縮めた Q と T は、2:1 の早期のずれで採用を見送った。鍵別に打撃の周波数を変える案にも一定の聴感上の利点は見いだせなかった。次は打音と弦の時間関係を個別の開発録音で確かめる。

[R107〜145 の発音の比較](../research/README.md#0120-までの発音の比較)は、0.12.0 の標準音源 J を変更しなかった理由も含めて記録した。音量の逆転と接触力の異常がなくても、聴き取れる部分音が抜ける場合がある。上側の部分音は基音と別に調べる。

- R109　Steinway D の G6 の掲載図を開発時の根拠に使う際は、表示の飽和と時間窓の影響を含める。0.12.0の再計算でも432行の集計範囲を確認した。
- R122・128　長さと線径だけを変えると発音全体が変わる。打点の幅と質量を分けてもフェルト L の弱打欠損が解消しない。R124〜141 の巻線の比較は77条件で8表を再現した。
- R143〜145　試作で常開の境界を89から92にした。関連する6ファイルの差分は `d130667` に適用する。離鍵後の総出力の基準に届かないのは271組中10組。診断を含む5表を再現。低域は離鍵36 ms後の鍵尾の応答、全帯域は部屋の残響も含む。

## 0.12.0

[正式版](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.12.0) は `b6d6f8b`。全曲再生、Windows の3回の独立ビルド、展開後の全31点の再生成、公開11点の[再取得と照合](releases/validation-0.12.md#配布物と公開後の照合)が完了。

[弦のうなりと《月光》のタイ](releases/validation-0.12.md)を観察する。打弦モデルは0.11.0を維持。運指の変更は音高や打鍵時刻に影響しない。全31点のうち《月光》4点を更新した。

- R117・118・133・140　[《月光》の低音のタイ](../research/experiments/recital07/ties.md)を6か所で復元し、旧版と MIDI のガイドも維持。第45・140小節の外声の延長は聴感で支持されず不採用。
- R129　[弦のうなりを観察する](guide/windows.md#弦のうなりを観察する)。F11 では主弦の基音から第4部分音までを比べられる。「弦から弦へ」のガイドにも追加。位相と振幅は音源の状態。響板の放射音、受動弦の音量、実機の実測値とは区別する。[試験方法](../tests/desktop_probe.md#弦の重なり)。
- R120　余韻の準備で[機構音の乱数列](../research/experiments/preroll106/README.md#r120機構音の開始位置)を曲中の標本に合わせた。4曲48地点のうち41地点で通し再生との差が縮小。残りは曲頭と最初の4秒にある7地点で同一。長い残響とペダル履歴の限界は引き続きある。

## 0.11.0

[公開タグ](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.11.0) は `e713574`。Windows パッケージの再生成、全曲の無音再生、全10ファイルの[再取得と照合](releases/validation-0.11.md#配布物と公開後の照合)が完了した。

前回の音源と演奏を維持し、[余韻付き再生、保持鍵の表示、手弾きの優先](releases/validation-0.11.md)をまとめた。準備は最大4秒分の合成。それより前からの響きや長いペダルの状態は完全には戻らない。

《月光》のガイドで第110小節付近からコーダまで同じ文が残っていた。28場面の間にも案内を入れ、49か所を確認。描画検査では[前版で混同した描画時間と更新間隔](releases/validation-0.10.md)を分けた。

- R114　観察鍵・押鍵・中央ペダルの保持を分けた。[途中再生の実画面](../tests/desktop_probe.md#同じ位置から余韻付きと即時の再生を比べる)で、13秒からの「弦から弦へ」は同じ CC66=127 で即時0、余韻3鍵（48、52、55）。13.31秒には高音72だけが押鍵中。Windows の検査28件と7組の無音切替を通過。

- R113　全音停止の直後に新たに弾いた音まで消える不具合を再現し、[入力ごとに全音停止位置を記録](../tests/host_continuity.md)して修正。Windows 28試験と無音切替7組を通過。模擬 MIDI 64条件12,864区間で配信漏れと処理時間超過はともに0。物理鍵盤の遅れは未検証。

- R108・110　[余韻付き再生](guide/windows.md#余韻を含めて途中から聴く)を追加。指定位置の最大4 ms前から音を出すと[4曲48位置](../research/experiments/preroll106/README.md)のうち曲頭4件で同等、他44件で通し再生との誤差が縮んだ。手弾きで中断したときは選択位置を保つ。
- R104　`9631952`。シークで作り直した打鍵をガイドの比較基準から除外。弾き直した鍵の波形自体は手動で観察できる。[R106](../research/experiments/preroll106/README.md) は《月光》26区間で通し再生との差を調べ、4秒さかのぼると500 msの誤差の中央値が −33.56 から −72.56 dBFS に縮んだ。即時操作を残し、R108で別のスレッドでの準備を実装した。
- [R103](../research/experiments/strike103/README.md) と [R105](../research/experiments/felt105/README.md) は、剛体での打弦力を近づけると弦の基音が弱打で消える問題を検査。緩和する補助ばねを加えると、通常打点の鍵102で指令97→98に対し両格子とも7 dB以上逆転。端寄りで逆転が消えても622打で欠損が共通し、J を維持した。次は打撃音と持続音を分け、過渡振動がどの放射経路で強まるかを調べる。
- [正式版](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.10.0) は `5a73f52`。独立ビルドと公開10ファイル、ガイド付き《月光》の全曲再生、展開物での編集と書き出しを[照合](releases/validation-0.10.md)。
- [R101](../research/experiments/shock101/README.md) は剛体に打ち当てた Model D のハンマーの実測と比較。A5、A6、D7、F7 すべてで弱打の励振ピークが高く、強打との比が小さい。次はフェルトと実際の弦を結合させて、弱打で基音が消える条件を調べる。
- [R99](../research/experiments/residual99/README.md) は高次モードの縮約を検査し、低い鍵の連打を変える全域版を棄却。[R100](../research/experiments/quadrature100/README.md) の高音限定の積分法 Z は数値参照に近づいた。[R102](../research/experiments/coupled102/README.md) で10万584打の強弱を確認したが、実録に対して最初の8 msが2資料で悪化し、別順序の試聴でも優劣を判断できず。各差分を研究用に保存した。

## 0.10.0 の検証

- R97　[曲の構成と見どころ](guide/windows.md#曲の構成と見どころ)を追加。Windows で28検査と7組の無音切替を通過。ガイドを開き、1680 × 1000 の非表示ウィンドウで《月光》全曲を再生。28場面、12,436回の描画、音声負荷平均6.90%、期限超過・欠落0。描画の壁時計95パーセンタイル31.84 ms。開発機の1試行で、実スピーカーは未確認。
- [配布候補の検証](releases/validation-0.10.md)は 28 件と分析 372 件、55,880 打の強弱、ガイドの映像 840 枚。全曲を再生成して 0.9.0 の31ファイルと照合した。音源は J、演奏は D。

## 0.9.0 公開後

- [R98](../research/experiments/closure98/README.md) は音として放射しない高次の弦モードもハンマーに返す試験。基音を励振する力の変化は、16 kHz 上限で次数が減る3境界に集中した。次は同じ力を通常レートで近似し、数値参照への差と実録への差を分ける。

- [R96](../research/experiments/leap96/README.md) は第41、42小節と反復、再現部の第136、137小節の12音で離鍵だけを変えた。16半音下がる下声に147〜153 msを取れたが、順序を変えた試聴で両者とも6組すべて保留。同梱 D を残す。
- [R95](../research/experiments/capo95/README.md) はカポ側の短弦を調査。4〜7 kHzのうち主弦・和差音から離れた線は既知の実録音の2打で見つかったものの、3強度での再現なし。検査できた帯域は限られ、前部消音の比較は未実施。モデル追加を見送る。
- [R94](../research/experiments/graze94/README.md) はソフト全踏みで複弦をかすめる整調。2か所の段差が縮み、独立側は連打の試作、作成側は音階の現行を選んだ。通常版を維持し、試作差分と28秒の比較生成器を保存。
- [正式版](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.9.0) は `bedd5f6`。Windows の独立ビルドと配布物の両 EXE が一致。[公開8ファイルの照合と映像の同期](releases/validation-0.9.md)も確認。
- [R92](../research/experiments/level92/README.md) は隣り合う鍵の音量を分解。B1全域の839組で実録の差の方が大きく、一律に平らにする根拠はない。ソフト全踏みで E1 → F1 に集中する変化は、複弦との接触を次に調べる。
- [R93](../research/experiments/room93/README.md) は B♭3 と B3 で反射の交差項の符号が逆。反射全体を遅らせると他の鍵に差が移り、短い4経路だけでは主対象の差が十分縮まらないため両方棄却。

## 0.9.0 の検証

- [確認内容](releases/validation-0.9.md)と[全曲の照合値](../distribution/masters/0.9.0.json)。[R87](../tests/action_motion.md) は断面の脱進、反発とダンパーの連動、[R90](../tests/desktop_probe.md#動きの履歴) は F8 の履歴とコマ送りを追加。音を止めずに直近2秒の動きを見直せる。
- [R89](../tests/receiver_partitions.md) は共鳴弦の休止を音源の時計に移した。分割で変化した245件を含む378件で出力一致。WAV の旧版との差は最大で24 bitの1単位。調律と演奏は維持。日常的な48 kHz の負荷と96 kHz の限界試験を分ける。
- [R91](../research/experiments/sync91/README.md) は異なる鍵の基音の谷を比較。74〜76、80〜82の一部で時刻が揃うが、3〜7半音の組では一律に揃いすぎるという予測を棄却。

## 0.8.0 公開後

- [R86](../research/experiments/tail86/README.md) の高音の保持。強打した鍵75〜88の上の部分音で、音量の回復が実録より小さい。基音は逆。実録の構造は同鍵の別の強さにも再現したが、2極と3極では先の位相と振幅を予測できる鍵が少ない。極の追加や打鍵ごとの乱数化を見送る。
- [R88](../research/experiments/arc88/README.md) は《月光》の減七和音と半音階の53音を変えた別解。全曲を生成して版名を伏せた8組の抜粋で比較。分散和音の内声を追いやすいとの所感は独立評価で確認できず、半音階は同梱の D に利点もあり、生成器のみ保存した。

- [R82・R85](../research/experiments/midi82/README.md) で歯車に MIDI の受信間隔優先を追加。既定は即時発音。間隔優先は平均約半区間遅れる。外部機器の打鍵感は未確認。[R84](../tests/desktop_probe.md) は手弾きの追従とシフト時のクリックを修正。

- [R83](../research/experiments/turn83/README.md) は保持音の左右の動きと音色の変化を分離。偏極間の放射の差を縮めた X は鍵46〜57には有効だが58〜69で再現せず棄却。左右が同じ録音を除き、[R70 の感度も確認](../research/experiments/front70/README.md#r83-でのステレオの再点検)。

- [0.8.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.8.0) は b3bb125。通常の CI と独立ビルドが成功し、公開した10ファイルを再取得して照合した。[配布物と実時間検証の結果](releases/validation-0.8.md)。
- [R81](../research/experiments/clock81/README.md) は同じ指令を11回繰り返すときに1打だけ半周期動かすと、直後の基音と次の打鍵に大きな差が生じ、同じ間隔に戻すと収束した。実録の時刻と音色を分ける推定は信頼できる条件が少なく、発射速度や打鍵時刻に揺らぎは加えない。

## 0.8.0 の検証

- [観察用の28秒と検証手順](releases/validation-0.8.md)。J と《月光》の演奏は 0.7.0 と共通。複数のライブ MIDI 入力が同じ鍵を重ねた時の早い離鍵を修正。独立した Windows ビルドの照合は[配布手順](../distribution/README.md)を参照。
- [R79](../research/experiments/glide79/README.md) は発音時の音程の揺れとうなりを分離。全鍵一律の音程移動を採用しなかった。[R80](../research/experiments/pulse80/README.md) は高音の近接振動を打弦力で駆動すると強打の一部が近づいたが、弱い打音が失われ、連打の厚みも薄く感じられた。差分を保存して製品への採用は見送った。

- 内部の観察に [`F6` の打弦力と `F7` の共鳴](../distribution/windows/MANUAL.md#ペダルと共鳴を観察する)を追加。新しい譜面は [弦から弦へ](../examples/inside.piano)。[受動弦](../tests/receiver_motion.md)の青は音源内部のエネルギーを見やすく変換したもの。C++ はライブラリと利用側の両方を再ビルドする。
- [R72](../research/experiments/touch72/README.md) で《月光》全6,532打の力を取得。力の大小だけでは音量の順位は決まらない。[R74](../research/experiments/budget74/README.md) のシフト時の打弦計算は B を採用。96 kHz・64フレーム、全鍵再打の期限超過は残る。
- [R75](../research/experiments/release75/README.md) では、離鍵直後の落ち方と400 ms後の音量を分けた。低音の離鍵を一律に遅くする根拠は得られなかった。

## 0.7 公開後

- [R69 のフェルト](../research/experiments/malleus69/README.md)は表層と芯の相対運動を解いた。鍵60の第6・7部分音は実録音によって目標が割れ、強打後の音色変化は3群とも遠ざかった。採用せず。
- [R70 の局所放射](../research/experiments/front70/README.md)は全成分を板の振動に通す F で隣り合う鍵の定位が飛んだ。上の部分音だけを通す G では解消し、発音時の部分音間の左右差が実録に近づいたものの、初動に退行があり、8組の独立試聴では選好保留。音源は 0.7.0 の J を維持。両案とも差分を保存した。

## 0.7 正式版の検証

[v0.7.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.7.0) は `a890f00`、CI [52552841502](https://github.com/Mugen-Ibi/Piano-Physical-Sound/actions/runs/52552841502) 成功。全11件を匿名取得して照合した。[Steinway D の開発用5区間](../research/experiments/voicing07/r4.md)では重心の平均誤差は縮小したが、差成分と帯域分布は全区間でわずかに悪化した。

[採用稿と確認結果](releases/validation-0.7-stable.md)。`fcca148` までの製品と研究記録は Windows と Linux の CI 成功。0.7.0 の譜面・MIDI・録音を28件固定し、Windows の product、verify、benchmarks をビルド。CTest 26件、研究の検査370件、無音の実時間全曲描画、停止と再開を確認。次の課題は主に中音の打撃と連打、短い打撃を見逃さず観察する方法。B2 は継続して未使用。

## 0.7 正式版に向けた開発

2026-12-29 の依頼で音源・《月光》・内部機構の表示について自律開発と検証済み成果の順次公開を再開。聴感の最終的な好みは未確認。旧実験の未使用群 B2 は開封せず、開発用実録の再利用を最終試験と区別する。

- 基準は `3516f18`。音源と譜面は v0.7.0-beta.1 と同じ。Windows 11 で製品・検証・計測の3構成をビルド、CTest 24/24。《月光》全曲の再出力と配布版は SHA-256 `2f01eb5dc6d6f2ddbdf0c20bde74a382a1ac91a58a2c5e6fad22e14563d44e55` で一致。作業用の実行ファイル・譜面・全曲 A は `artifacts/cycle07/baseline`。開始時の安定版は v0.6.0。
- 音源は強い高音、連打は同鍵の再励振と機構の戻りを調べる。単音だけでなく和音と楽曲で確かめ、強弱の逆転、余韻の消失、明瞭さや実時間性能の重大な悪化があれば採用しない。無作為変動・後段 EQ・残響の追加で覆わない。
- 演奏は全曲の構成から設計し、原譜との照合と奏法の確認を行う。旧音源・旧演奏を A、新音源・旧演奏を B、旧音源・新演奏を C、新音源・新演奏を D として曲頭から合成する。無補正の全曲と音量を合わせた抜粋を分け、識別・好み・実録への近さを区別する。
- 内部表示は音源の打撃、弦の振動とダンパー状態を読み取る。描画のために音響処理を待たせない。表示有無で音の一致、操作と実時間負荷を確認する。
- 音源からの観察は `409a89d`、Windows と Linux の CI は `320c880`。[内部表示の検査](../tests/desktop_probe.md)は実際に既定の WASAPI を開き、出力を無音にする。音源をリセットしない位置移動で同じ打撃を2回見せる不具合、半分踏んだソフトで弦を完全に外す誤表示を修正。画面全体は打弦に同期、断面は F5 で拡大した動きと同期表示を切り替える。
- 内部表示 `ec597b8` と演奏 `7e13553` を統合。各時点の Windows と Linux の CI が成功。[beta.2 の検証](releases/validation-0.7-beta2.md)では音響計算を変えず、新演奏 C を全曲・ホール・MIDI と11対の比較に保存する。実録と高音の比較、再打の研究、歌と反復和音の再検討を継続。正式版での音源と演奏の交互作用は改めて検査する。
- 2026-12-29 23:34 JST に [v0.7.0-beta.2](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.7.0-beta.2) を公開。コミット `c955975` で[両OSのCI](https://github.com/Mugen-Ibi/Piano-Physical-Sound/actions/runs/52540769954)成功。9ファイルを公開URLから取得し、全数を配布前のSHA-256と照合。正式版の比較対象としてこの版の譜面と出力を凍結した。
- [R61](../research/experiments/unison61/README.md) は同音弦ごとの接触を解く2案を棄却。28組の再打で立ち上がりの平均誤差がほぼ変わらず、88鍵の同時再打で処理時間が倍を超えた。打弦を細分化するだけの追試は行わない。
- 音源には[V07 の J](../research/experiments/voicing07/integration.md)を統合。強打直後の突出を減らせた。比較用に H（0513a17）と I（c449874）を残す。実録の特定帯域や離鍵に一部悪化あり。9曲とホール版、旧版と新音源の繰り返し負荷、低音の一致、Steinway C の3種の離鍵を検査。96 kHz・64フレームでの全鍵の同時再打は新旧とも期限超過があり、実時間の通常条件と区別する。
- [R62](../research/experiments/repeat62/README.md) は加速中の弱い連打が実録に近づいても、等間隔では主に音量が落ちた。反発履歴を固定してもほぼ同じ結果になり棄却。[R63](../research/experiments/attack63/README.md) は弦の伸びによる2倍成分を局所振動と組み合わせた。強打の高域で実録群により改善と悪化が逆転し棄却。どちらも H での試作で、製品の J には加えない。
- 新演奏を統合した `13fc28b` は[Windows と Linux の CI](https://github.com/Mugen-Ibi/Piano-Physical-Sound/actions/runs/52547843052)成功。[一時停止](../tests/host_continuity.md)では実演のない演奏の余韻と内部表示を一緒に保つ。停止中に別の鍵の断面を選択し、同じ音源の続きから再生できることを Windows の製品・検証ビルドで確認。途中で実演した場合やシークの時は保持鍵の再構成になる。
- [4鍵同時の接触計算](../research/experiments/budget07/README.md)を AVX2 に採用。同じ音源の単独計算と波形が一致。96 kHz で88鍵同時再打の打鍵サイクルを約19%短縮。シフト交替の限界負荷には課題あり。[R65](../research/experiments/mid65/README.md)の中音域で同相の振動に負荷を増やす案は、強打の第1部分音に対する上の部分音の変化が実録3群で遠ざかり棄却した。
- 一時停止の統合 `3dc1466` と同時打鍵の統合 `4a7044e` は Windows と Linux の CI が成功。後者で R16 の接触観測を分離した予測関数に対応させ、実際に計算した両経路の力に相違なし。接触計測の挿入箇所とパラメーターの登録漏れを CI で確認する。
- [R66](../research/experiments/onset66/README.md) は中音の上音の周期性が強打で近づいた一方、弱打と離鍵後に悪化。鍵57で約440 Hzが長く残る。[R67](../research/experiments/radiation67/README.md) は駒から耳までの相対時間を加えても中音の左右の一致度、モノ化損失の誤差が拡大。どちらも棄却。旧・新の演奏と音源を切り替える[試聴ページ](../research/experiments/recital07/listen/build.py)は `29f4528` に統合。公開用の4条件は J と採用した演奏に固定する。
- 演奏は[反復で打鍵を変える全曲](../research/experiments/recital07/concert.md)。[聴取比較](../research/experiments/listening07/README.md)では、旧44回答の設問・配布信号を調べ、識別と好みを分けて比較。J での4条件の全曲は作業用 `artifacts/cycle07/concert` 直下の A〜D。D は `729f160d0be5cede36469dedb924b8fce9533042cb5ab609a914ebad61ec4c0a`。別の `concert-checked` 直下の C と D は診断用に2音を省いたファイルで、聴取と配布には使わない。

## 0.7.0-beta.1 までの経緯

開発・研究・配布記録を `main` に統合した。統合前の[配布記録](https://github.com/Mugen-Ibi/Piano-Physical-Sound/blob/a4c1dd4d30f6b5727f4b8d3644baf65570df6a43/docs/RESUME.md)、[音響研究](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/45da3002790869a09a3f71cabe139bb6170e36e8)、[演奏の試作8曲を含む譜面](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/0489b4f73cf989197ce5192e9d3dc7b85cde335e/examples)は各コミットから参照できる。

ベータ版の公開で一度自律反復を終了した。当時の[半自律型の研究方針](rd07/listen-first.md)と試聴方法を以下に残す。

- [v0.7.0-beta.1 を公開済み](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.7.0-beta.1)。試聴集を展開して `Listening/index.html` を開く。この端末では `dist/0.7.0-beta.1/Listening/index.html`。全曲は同じ階層の `Atelier/Recordings`。
- まず音源を揃えて演奏を比較する。《月光》第3楽章は第1・76小節の「声部の透明さ」、第21・188小節の「劇的な対比」。石段のこだまは和音に続く小さな応答と低音の引き際。次に同じ演奏で音源を比べる。石段のこだまは v0.6.0 に未収録。
- 曲とおよその位置、どう感じたか、どちらが好みか、差がない・迷う等をそのまま記録する。原因は別に検討する。課題に応じて競合仮説、実験、比較用音源の提示までを自律実行し、感性に関わる採否と次の課題は本人の試聴を受けて決める。
- 自前の物理音源を実用条件で実ピアノと識別できない目標は未達。[最終評価](rd07/eartrial.md)は未実施。聴感で実録に最も近いと確認した版はない。

## 採用版と研究の記録

- 現在の採用版は 3433956。**音は変わっていない。** [R32](rd07/trim.md) の 28792b5 と公開音響を照合済み。[構成](architecture/components.md)・[係数](architecture/parameters.md)。研究用の可逆試作は本体と分ける。
- [R48a・b](../research/experiments/strike48/README.md) で現行と R32 の開発402演奏一致。連打の実録は GPT 6.3 Astra の4セッションで48/48識別。24演奏・17鍵・1台。同じ録音の2窓を独立に数えない。[自由記述](../research/experiments/strike48/descriptions.md)・[離鍵の低域](../research/experiments/stop48/notes.md)・[上音の揺れ](../research/experiments/sustain48/README.md)・[36 ms境界](../research/experiments/tap48f/README.md)。以前の [M1](rd07/listen-maps.md) と [R44d](rd07/weak-listening.md) とは問題が異なる。
- [R49a・b2](../research/experiments/unison49/README.md) 12条件×28演奏を検算。[R49c–e](../research/experiments/unison49/ears.md) 現行対試作 both、自然さは試作6・現行2・差なし16、ABX 18/24。汎化する改善を確認できず不採用。実録への近さで両順とも無踏み69Pの切れ際が弱い。B2 は未開封。
- [R49f](../research/experiments/real49/README.md) 実録同士の差を12組で両順調査。反復と強弱、個体・録音条件の差を区別。[低音の実録](../research/experiments/low50/README.md)は離鍵で約100 Hzの山が目立つ。マイク・部屋・録音個体の寄与は不明。
- [R50a](../research/experiments/return50/README.md) 中音の落下・鍵盤復帰を増強すると弱打で過大。[R50b](../research/experiments/transfer50/README.md) 打弦と組み合わせ、弱打の一部で近づくが B1 高音のアタック・MAPS 和音等で悪化。[R50c・d](../research/experiments/transfer50/ears.md) map3Half を12録音で両順聴取。自然さは試作1・現行3・差なし20、近さは6・2・16。54と69で近さが逆転、採用しない。[R50e](../research/experiments/isolate50/README.md) 分離介入で保持音差の原因を確認、ずれ選択の丸めを再検算。B2 は未開封。
- [R51a](../research/experiments/fast51/README.md) 93Pで実録の後半の再励振が小さい。機構の不達と弱音を区別できない。[R51b・c](../research/experiments/flight51/README.md) 残振動の位相を反映した飛行は初打のみならず打撃間も一部改善、包絡悪化、極短時間で指令上書き。[直接聴取](../research/experiments/flight51/ears.md)に一貫した支持なし。j35 は同一対の誤りで除外し原本維持。
- [R52a〜e](../research/experiments/catch52/README.md) 鍵盤復帰の36 ms境界。finish3 は48 kHzで1標本ずれの最大残差を単音で約32 dB縮小し、6鍵でも入力順の副作用を回避。402演奏中8件の最後で差が生じ、自然さは試作4・現行2・差なし18、ABX 13/24。研究用に保留。
- [R53a・w](../research/experiments/window53/README.md) 同じ単音24鍵で実録識別。発音40 ms前から24/24、+0で21/24、+20で15/24、+250で14/24。[逆順 R54a](../research/experiments/onset54/README.md) +0 は15/24、先に鳴った音を19/24選択。帯域で強弱が逆転。左右だけの対照は独立8セッション全32件で差なし。音高・時間の対照は通過、**ステレオ知覚は未確認**。識別しにくいと結論しない。
- [R53b–e](../research/experiments/bridge53/README.md) 92モード板との双方向結合。wire は連打包絡が改善、通常単音・和音で悪化。両順12演奏の直接評価は自然さ9対3、近さ4対8、各12件同票。採用見送り。[R53f](../research/experiments/isolated53/README.md) 各鍵で板を分離しても和音の悪化が大半残る。[R53g](../research/experiments/mobility53/README.md) 低中音の122部分音で初期の見かけの音高誤差3.85→4.84 cent、後期の変化量誤差3.44→4.87 dB。36は初期ピークが探索端。弦内と音圧を区別する。
- [R54b](../research/experiments/sources54/README.md) 全90開発単音で7経路を分離、強打の最初5 msが合成で強い28/30。[R54d](../research/experiments/onset54/matched-results.md) 同じ16鍵で強弱を比較。1.5 kHz以上の実録判別は弱打4→逆順1、強打15→12正解。弱打の背景と音の弱さを分ける。
- [R54c](../research/experiments/path54/README.md) 局所放射の空気遅延で強打の初動は近づくが幅やスペクトルで悪化。[R54e〜g](../research/experiments/path54/abx.md) 自然さ2対2・差なし20、近さ24件全て同票、現行とのABXは16/24。不採用。
- [R55a](../research/experiments/bottom55/README.md) 12案×402演奏。レールの力を1 msに広げて弱打の3.5〜8.5 kHzの量が改善、1.5〜3.5 kHzで退行。[R55b〜f](../research/experiments/bottom55/ears.md) 同じ12弱打の両順で自然さ1対1・差なし22、近さ全同票、現行とのABX 13/24。底付きの遅延も順序によらない支持なし。現行維持。
- [R55g](../research/experiments/phase55/README.md) 底付きの時刻を乱数位相を含めて移しても強弱と帯域で結果が異なり不採用。
- [R56a](../research/experiments/precursor56/README.md) 16鍵×同ペダル強弱、16セッションで発音240 ms前の35 msだけで実録64/64識別、発音後120 msでも56/64。背景だけの合成は全32件が書出しディザと完全一致。環境の手掛かりをピアノの差と混同しない。背景の追加は行わない。
- [R57a](../research/experiments/beats57/README.md)・[b,c](../research/experiments/wound57/README.md) 第5〜12部分音の回復不足に着目。偏極差と2本の調律差を分離。[R57d〜i](../research/experiments/wound57/ears.md) wide は実録との近さで36・39が両順とも支持、30で両順とも過剰、自然さ11対11・同票2。full の近さは j110 が対照で失敗し片順のみ。採用見送り。[R57j](../research/experiments/grand57/README.md) 既知グランドB1の400件で36・39は逆に揺れず35・40が大きい。同じ鍵への一律補正は避ける。
- [R56b〜e](../research/experiments/mute56/README.md) 機構放射を取り除くと高音離鍵を損ない、弱打・連打で識別。自然さも現行20対試作0・差なし16。消音は棄却。
- [R57k](../research/experiments/wound57/horizon.md) 試聴した区間で動きを再測定。上音の強度比には退行。[R58a〜c](../research/experiments/twin58/README.md) 2本巻線の各弦に第2偏極を与えた試作は、部分音の回復量で36・39の誤差をわずかに縮め、30・33で拡大。97/402演奏に音の変化。採用しない。
- [R58d〜i](../research/experiments/twin58/ears.md) 12件を両順で比較。H2〜4限定では現行とのABX 13/24、H5以上では24/24。高次の揺れは実録への近さで15対6・同票3、自然さでは1対22・同票1。単純な間隔拡大は棄却。
- [R59a〜e](../research/experiments/contact59/README.md) 7f918eb。打弦の定荷重・台形・差商と速度減衰。仕事の誤差は縮小したが、反復28件の立上りは7.689→7.676 dB、高域に退行。未採用。別の聴感やB1検査は配布後に再判断する。
- **配布記録**　2026-12-27 12:43:57 UTC、製品 bfca398 とタグ v0.7.0-beta.1 で GitHub Pre-release を公開。試聴集 f1244aa、[9曲の選定](releases/performances-07.md)、[検証・ハッシュ](releases/validation-0.7.md)・[再現手順](releases/distribution-07.md)。Windows と試聴集の ZIP および各照合ファイル、計4点のサイズと SHA-256 が一致。新規公開に別途承認は不要。既存のタグ・資産および確定済みのローカル配布物を上書きしない。
- DEMO07は音響3433956。音源比較 e107 は8曲22区間の両順で自然さの優劣保留、演奏選定はEchoだけ改訂、j113で《月光》の従来演奏を維持。9曲の分割聴取w117・f118で硬い強打、均質な反復、低音の重なり。96 kHzの無音出力で《月光》全曲に期限超過なし。シーク直後の再開修正0e66ea1と診断05e61bf・702eeedも main に含まれる。
- [R60a](../research/experiments/carry60/README.md) は研究用の17条件を保存して中断。164・166小節の最低音を再打直前に約4.9 dB弱めても、後続4音の対残差比の変化は両方で +0.5 dB 未満。聴感未検証、未採用。次の課題の候補は強打、同音反復、低音の重なり。本人の意向で優先順位を決める。
- 打弦 [R45f](../research/experiments/velocity/compliance45/plan.md) は curve-noL だけ次の検査に残した。未聴取。[R45g](../research/experiments/velocity/shockaudit45/README.md) は検算済み。R41p p1 の Win・Linux 集計 1ed94cf2 を検算、257標本ごとの再設定で効果が逆転し統合しない。
- **後回し**　[A12b](architecture/frame-performance-plan.md) b1 初回976対完走。短時間の SSE2 held・one、長時間の AVX2 repeat0・SSE2 repeat127 で期限超過の警報。short と long 両方で予定の再検査が必要。[A12c](../research/benchmarks/mechanism/layout12/README.md) は相対アドレスの移動を特定、速度への因果は不明。採用せず待機。R41n n1 は未計時。R46e e1 は6本ビルド後に MSBuild が短縮した tlog 名に対応できず停止、性能・音響結論なし。

## 本人の試聴から課題を定めた後の再開手順

1. `git status --short --branch -uall` で作業場所と変更を確認する。`main` で `git fetch origin` 後、`git log -5 --oneline`、`git rev-list --left-right --count HEAD...origin/main`、`git ls-remote --heads origin main` を照合する。R60a 収録は 602f9d3、集計は c7fc733、結果は 2aceed6。`git show 88f6a73:docs/RESUME.md` に16:16時点の全実験と[さらに前の履歴](archive/RESUME-20261227-1210.md)。研究記録の保存、本体への採用、リリースは別の判断。
2. Windows は `artifacts/research-env/Scripts/python.exe -X utf8 -B`、Ubuntu は `artifacts/architecture/linux-env.sh`。BLAS・OMP 各1スレッド。既存計測器のバイトは固定。復元は `research/reproduce.py`。原本・失敗例・他者の変更を保持、再試行は新規の名前に記録する。
3. 開発・既知反復の MAPS、B1、Iowa、Plath を最終評価に使わない。[B2](rd07/bivib-upright.md) は .15 分割転送完了。CRC と一覧、880件の順序付き SHA-256 を2回照合（93810a9d0e910d2f）。候補固定まで波形・特徴量は未使用で維持。試験待ちの資料は聴取・解析対象から除く。
