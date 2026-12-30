# Atelier  ·  Piano Physical Sound

Windows 11 x64 用の物理モデリングピアノ。88 鍵の手弾きと、GPT が書いた演奏の両方を同じ音源で鳴らせます。DAW、サンプルライブラリ、API キーは不要です。

[演奏を始める](#すぐに弾く)　·　[ソースの構成](#ソースの構成)　·　[ビルド](#ソースからビルド)　·　[研究の入口](research/README.md)　·　[文書一覧](docs/README.md)

**[Atelier 0.13.0 をダウンロード](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/Atelier-0.13.0-Windows-x64.zip)**　Windows x64 版の ZIP を展開し、`Atelier/Piano.exe` を起動してください。11曲のステレオ WAV と MIDI は `Atelier/Recordings` にあります。[リリースと SHA-256](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.13.0)・[操作ガイド](distribution/windows/MANUAL.md)・[変更点](distribution/windows/CHANGELOG.md)

**[指を離す速さで、響きがどう変わるかを見る](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/Atelier-release.mp4)**　24秒の練習譜です。4秒からはダンパーが閉じるまでの紫の目盛りを、8秒からは連打の合間にできる隙間を追ってみてください。[音だけを聴く](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/release.wav)・[画面を見る](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/Atelier-release.png)・[手弾きで試す](distribution/windows/MANUAL.md#指を離す速さを比べる)

**[同じ鍵の3本の弦を見る](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.12.0/Atelier-unison.mp4)**　「弦から弦へ」の28秒。6秒付近で色の針が開き、3本の振動が互いに弱め合います。8秒で打弦力に、12秒で中央ペダルに切り替わります。[基音](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.12.0/Atelier-unison.png)・[第2部分音](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.12.0/Atelier-partial.png)・[音だけを聴く](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.12.0/inside.wav)

**[《月光》第3楽章を聴く](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/moonlight-iii.wav)**　約6分55秒。0:29 と 2:03 で同じ旋律の歌い方が変わり、3:23 からは左手が歌います。6:25 の Adagio では二度目の低音に耳を澄ませてください。[ホール版](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/moonlight-iii-hall.wav)・[演奏の設計と試聴位置](docs/moonlight.md)

**[《月光》で低音を残すときの指とダンパー](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.12.0/Atelier-ties.mp4)**　第9〜12小節付近の8秒を2回。後半では G♯3 を小節の終わり近くまで押さえます。F4 → F8 で同じ動きを確かめられます。[6か所の比較](research/experiments/recital07/ties.md)

**[《月光》の全曲で鍵盤の奥を見る（0.9.0）](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.9.0/Atelier-moonlight.mp4)**　0:29 は左手が繰り返す伴奏、3:49 は低いトレモロ、6:18 はトリルの鍵に注目してください。アプリでは F4 → F8 で[直近2秒の動き](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.9.0/Atelier-history.png)を見直せます。曲を聴きながらグラフをドラッグすると、その時点の[ハンマーとダンパーの動き](docs/guide/windows.md#連打やペダルを見直す)を確認できます。

**[途中から聴くときの余韻を比べる](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.11.0/Atelier-entrances.wav)**　各組は通し再生の抜粋、通常の途中再生、余韻付き再生の順です。0:15 では「弦から弦へ」の低い3音、0:52.5 では《月光》最後の和音に注目してください。[通常の画面](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.11.0/Atelier-immediate.png)・[余韻付きの画面](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.11.0/Atelier-pickup.png)・[8組の聴き方](docs/releases/validation-0.11.md)

**[11場面の聴き比べをダウンロード](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.7.0/Atelier-0.7.0-Listening.zip)**　別の ZIP をすべて展開し、`Listening/index.html` を開きます。旧版の音源と演奏を別々に切り替えられます。高音を強く弾いたときの変化は C → D、同じ楽器での弾き方の違いは B → D で聴けます。[比較用 WAV](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.7.0/moonlight-iii-comparison.wav)・[4条件の測定結果と制約](docs/releases/validation-0.7-stable.md)

[0.7.0 の内部表示の動画](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.7.0/Atelier-interior.mp4)と、旧演奏の[0.6.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.6.0)、[0.7.0-beta.1](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.7.0-beta.1)、最初の新解釈を収録した [0.7.0-beta.2](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.7.0-beta.2) も入手できます。GitHub のソースアーカイブに実行ファイルや録音は含まれません。

[コンサートグランドの音響モデル](docs/acoustics/grand.md)では、響板の振動と左右の位置に届く音を GPU であらかじめ計算し、手弾きでも書き出しでも同じ応答を使います。通常のビルドと演奏に CUDA や専用 GPU は不要です。音の出力はステレオで、WAV は 48 kHz・24 bit・2 チャンネルです。

## すぐに弾く

`examples/inside.piano` を開いて `F9` → `Enter` の順に押すと、3本のペダルと弦の様子を28秒で追えます。F4 で内部を開き、鍵盤の中央のドを右クリックして F11 を押すと、[3本の弦を1本ずつ](docs/guide/windows.md#弦のうなりを観察する)観察できます。《月光》にも全曲ガイドがあります。`Tab` で曲の構成を開き、聴きたい場面を選んで Shift + Enter を押すと、[直前の余韻](docs/guide/windows.md#余韻を含めて途中から聴く)も一緒に再生できます。[ガイドの使い方](docs/guide/windows.md#曲の構成と見どころ)

1. Piano.exe はインストールやアカウント登録なしで使えます。画面右上で出力機器を選びます。1チャンネルの機器には左右を平均して出力します。
2. 画面の鍵盤をクリックするか、PC の A、S、D、F でド、レ、ミ、ファを弾きます。Z / X でオクターブ移動、1〜9 で強さを選び、Shift と同時に押すとアクセントが付きます。MIDI 鍵盤は画面右上で選択します。
3. 「楽曲を開く」で examples 内の曲か手元の MIDI を開き、Enter で再生します。ロールをクリックすると曲の途中に移動します。
4. **「強弱を編集」** で音を選び、棒を上下にドラッグします。F2 で 1〜127 の数値入力、F3 でその音を試聴、Ctrl + Z で元に戻せます。「音色設定」の **強弱幅** を右に動かすと、同じ打鍵でも抑揚が強くなります。詳しくは[編集操作](docs/guide/windows.md)を参照してください。
5. Ctrl + S で楽譜または読み込んだ MIDI を別名保存します。「MIDI 保存」「WAV 保存」には編集結果が反映されます。既存ファイルには上書きしません。手弾きの録音はこの版の対象外です。

**グランドの中を見る**　F4 で内部を開き、弦をクリックするか鍵盤を右クリックすると1鍵に固定できます。← → で半音ずつ移動し、「固定中」で自動追従に戻ります。F5 で断面だけをスローから打弦同期に切り替えられます。音色と演奏の速さは変わりません。F6 で現在の打弦力を開き、「基準に残す」を押して次の一打と比べられます。F7 は共鳴の表示を切り替えます。[ペダルを使った観察手順](distribution/windows/MANUAL.md#ペダルと共鳴を観察する)

**鍵をゆっくり戻す**　N を押したまま PC の演奏キーかマウスの左ボタンを離します。MIDI 鍵盤が離鍵速度を送る場合は、歯車から「MIDI　離鍵の速さを使う」をオンにします。[譜面](docs/guide/score.md)では音符の末尾の `lift=` で指定します。

**MIDI で和音をずらして弾く**　歯車の[「MIDI　受信間隔を優先」](docs/guide/windows.md#入力の間隔を優先する場合)で、近い時刻に届いた打鍵の間隔を保ちやすくなります。発音までの時間が増えるため、既定は「すぐに鳴らす」です。

| 例 | 試せる表現 |
|---|---|
| [ベートーヴェン《月光》第3楽章](examples/moonlight-iii.piano) | 提示部の反復を含む全曲。分散和音の頂点での踏み替え、左手に移る旋律、カデンツァと Adagio。[聴きどころと検証](docs/moonlight.md) |
| [指を離す速さ](examples/release.piano) | F9 → Enter で中央のドの打弦、連打、ハーフペダル、和音へ。最後は一番上のソだけがゆっくり戻る |
| [弦から弦へ](examples/inside.piano) | 3本のペダルと弦の本数の違いを観察する28秒。最初は C3 を右クリックして、半踏みで変わる共鳴に注目 |
| [タッチの聴き比べ](examples/touch.piano) | 同じド・ミ・ソを4回弾き、均等 → ソ → ミ → ドの順で強調。後半は中央ハの5段階の強弱 |
| [石段のこだま](examples/echo.piano) | 6/8 拍子。強打のすぐ後に弱く弾き直す反響、低音だけのソステヌート、途中で左手に移る旋律 |
| [雫の階段](examples/steps.piano) | ニ短調、3拍子の高音練習曲。鍵盤の最高音 C8 での打撃と、最後に弱音ペダルで弾く同じ動機の余韻を聴き比べる |
| [光の綾](examples/prism.piano) | 和音の上声から内声へ、さらに左手へと旋律を受け渡す変ニ長調の小品 |
| [雨上がりのホーム](examples/platform.piano) | 5拍子の 3+2、ソステヌートで残す低音、弱音での主題の回帰 |
| [引き潮の灯](examples/tide.piano) | 夜想曲、旋律の山、控えめな内声、余韻を残す踏み替え |
| [最終便のあとで](examples/tram.piano) | シャッフル、裏拍の軽重、ペダルを外して歩く低音 |
| [糸車](examples/spindle.piano) | 二声の強弱を交代させ、節目にだけ浅くペダルを加える |

**ペダルを試す**　左手の音を押したまま V を押し、V だけを残して別の音を弾くと、最初の音だけが伸びます。Space は全踏み、B はハーフ、C はソフトです。画面のバーをドラッグして深さを調整できます。Esc で全音停止です。

**ステレオで聴き比べる**　「残響」を左端の 0% にすると室内反射を切れます。中央の 100% では近くで聴く響き、右半分ではホールの余韻が次第に加わります。「光の綾」の旋律と左手のつながりを 100% と 150% で比べてみてください。[音の広がりと残響の測定](docs/acoustics/room.md)

## GPT に依頼する

このディレクトリでファイルの編集とコマンド実行ができる GPT 環境を使います。例えば「雨上がりのホームを別名で改訂して。9〜12 小節の低音を少し弱めて、最後の4小節は今のまま。変更前後の区間 RMS を比べ、試聴できる WAV と MIDI を作って」と依頼できます。

[楽譜仕様](docs/guide/score.md) と [連携と制作例](docs/guide/composition.md) を GPT に伝えると、生成したファイルを次のコマンドで扱えます。自然言語を解釈するのは外側の GPT です。アプリから LLM への API 呼び出しはありません。

~~~powershell
.\atelier.exe check examples\platform.piano
.\atelier.exe notes examples\prism.piano
.\atelier.exe velocity examples\prism.piano inner.piano 3=76
.\atelier.exe analyze examples\platform.piano
.\atelier.exe play examples\platform.piano
.\atelier.exe midi examples\platform.piano my-take.mid
.\atelier.exe render examples\platform.piano my-take.wav
~~~

## ソースの構成

`main` で製品と研究を管理しています。Windows 版のビルドに使うソースは次の3か所です。

| ディレクトリ | 内容 |
| --- | --- |
| [engine/](engine) | 88鍵の物理音源。C++20、[組み込み用の C API](docs/architecture/api.md)、計算済みの響板係数 |
| [applications/](applications) | Windows GUI、CLI、楽譜・MIDI、編集、再生、WAV 書き出し |
| [examples/](examples) | 「弦から弦へ」と「指を離す速さ」を含む11曲の譜面 |

[製品の回帰テスト](tests/README.md)は `tests/` だけを追加すれば実行できます。製品のビルドと CTest は `research/` に依存しません。

研究は [research/](research/README.md) に集約しています。[実験](research/experiments)・[分析ツール](research/tools)・[性能計測](research/benchmarks)・[測定記録](research/measurements)・[分析テスト](research/tests) を目的別に参照できます。[配布用 ZIP の作成](distribution/README.md)では、このうち分析テストと収録音の照合も実行します。

## ソースからビルド

Windows x64、CMake 3.24 以上、Visual Studio の C++ ビルドツールと Windows SDK を使用します。リポジトリ直下で実行してください。製品だけを作る場合、Python、CUDA、研究データは不要です。

~~~powershell
cmake --preset product
cmake --build --preset product -j 8
cmake --install build-product --config Release --component Runtime --prefix build-product/installed
.\build-product\installed\Piano.exe examples\tide.piano
~~~

`build-product/installed` に `Piano.exe`、`atelier.exe` と譜面が入ります。前節の CLI 例はこのフォルダーで実行できます。WAV と MIDI を含む ZIP の作成は[配布手順](distribution/README.md)を参照してください。

| 目的 | コマンド | 出力先 |
| --- | --- | --- |
| GUI と CLI を作る | `cmake --preset product` → `cmake --build --preset product` | `build-product/` |
| 製品を検証する | `cmake --preset verify` → `cmake --build --preset verify` → `ctest --preset verify` | `build-verify/` |
| Windows の性能計測器を作る | `cmake --preset benchmarks` → `cmake --build --preset benchmarks` | `build-benchmarks/` |

配布時のソースは [v0.13.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.13.0)、[v0.12.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.12.0)、[v0.11.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.11.0)、[v0.10.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.10.0)、[v0.9.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.9.0)、[v0.8.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.8.0)、[v0.7.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.7.0)、[v0.6.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.6.0)、[v0.7.0-beta.1](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.7.0-beta.1)、[v0.7.0-beta.2](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.7.0-beta.2) に固定しています。各タグを使う場合は、その版の手順に従ってください。

## 文書

[演奏・編集](docs/guide/windows.md)　·　[楽譜の仕様](docs/guide/score.md)　·　[設計と保守](docs/architecture/README.md)　·　[音響モデル](docs/acoustics/model.md)　·　[リリースごとの検証](docs/README.md#配布と検証)　·　[研究の現在地](docs/RESUME.md)

[目的別の文書一覧を開く](docs/README.md)
