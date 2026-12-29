# Atelier  ·  Piano Physical Sound

Windows 11 x64 用の物理モデリングピアノ。88 鍵の手弾きと、GPT が書いた演奏の両方を同じ音源で鳴らせます。DAW、サンプルライブラリ、API キーは不要です。

**[Atelier 0.7.0-beta.1 と比較試聴集をダウンロード](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.7.0-beta.1)**　プレリリース版です。音源を更新し、石段のこだまを改訂しました。《月光》第3楽章は4つの別解釈を試した上で従来の演奏を維持しました。[9曲の譜面](examples)・[操作ガイド](distribution/windows/MANUAL.md)・[主な変更と制約](distribution/windows/CHANGELOG.md)・[演奏の選定と比較](docs/performances-07.md)。

**[安定版 Atelier 0.6.0 をダウンロード](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.6.0)**　Windows x64 用の `Atelier-0.6.0-Windows-x64.zip` を展開し、`Atelier/Piano.exe` を起動してください。8曲のステレオ WAV と MIDI は `Atelier/Recordings` にあります。GitHub のソースアーカイブには実行ファイルと録音は入りません。

**ベートーヴェン《月光》第3楽章**　[全曲を聴く（WAV・7分10秒）](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.6.0/moonlight-iii.wav) ・ [11か所を聴き比べる](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.6.0/moonlight-iii-comparison.wav) ・ [聴きどころと再生方法](docs/moonlight.md)

0.6.0 では強く弾いた中高音の立ち上がりと低音の余韻を調整し、《月光》の演奏を全曲にわたって改訂しました。第76小節で左手に移る旋律、コーダのトリルから二つの低音へ移る間合いを聴いてみてください。[音源と演奏の効果を分けた検証](docs/validation-0.6.md)には、実際のピアノの録音から遠ざかった点も記しています。

[コンサートグランドの音響モデル](docs/grand.md)では、響板の振動と左右の位置に届く音を GPU であらかじめ計算し、手弾きでも書き出しでも同じ応答を使います。通常のビルドと演奏に CUDA や専用 GPU は不要です。音の出力はステレオで、WAV は 48 kHz・24 bit・2 チャンネルです。

## すぐに弾く

1. Piano.exe はインストールやアカウント登録なしで使えます。画面右上で出力機器を選びます。1チャンネルの機器には左右を平均して出力します。
2. 画面の鍵盤をクリックするか、PC の A、S、D、F でド、レ、ミ、ファを弾きます。Z / X でオクターブ移動、1〜9 で強さを選び、Shift と同時に押すとアクセントが付きます。MIDI 鍵盤は画面右上で選択します。
3. 「楽曲を開く」で examples 内の曲か手元の MIDI を開き、Enter で再生します。ロールをクリックすると曲の途中に移動します。
4. **「強弱を編集」** で音を選び、棒を上下にドラッグします。F2 で 1〜127 の数値入力、F3 でその音を試聴、Ctrl + Z で元に戻せます。「音色設定」の **強弱幅** を右に動かすと、同じ打鍵でも抑揚が強くなります。詳しくは[編集操作](docs/windows.md)を参照してください。
5. Ctrl + S で楽譜または読み込んだ MIDI を別名保存します。「MIDI 保存」「WAV 保存」には編集結果が反映されます。既存ファイルには上書きしません。手弾きの録音はこの版の対象外です。

| 例 | 試せる表現 |
|---|---|
| [ベートーヴェン《月光》第3楽章](examples/moonlight-iii.piano) | 提示部の反復を含む全曲。分散和音の頂点での踏み替え、左手に移る旋律、カデンツァと Adagio。[聴きどころと検証](docs/moonlight.md) |
| [タッチの聴き比べ](examples/touch.piano) | 同じド・ミ・ソを4回弾き、均等 → ソ → ミ → ドの順で強調。後半は中央ハの5段階の強弱 |
| [石段のこだま](examples/echo.piano) | 6/8 拍子。強打のすぐ後に弱く弾き直す反響、低音だけのソステヌート、途中で左手に移る旋律 |
| [雫の階段](examples/steps.piano) | ニ短調、3拍子の高音練習曲。鍵盤の最高音 C8 での打撃と、最後に弱音ペダルで弾く同じ動機の余韻を聴き比べる |
| [光の綾](examples/prism.piano) | 和音の上声から内声へ、さらに左手へと旋律を受け渡す変ニ長調の小品 |
| [雨上がりのホーム](examples/platform.piano) | 5拍子の 3+2、ソステヌートで残す低音、弱音での主題の回帰 |
| [引き潮の灯](examples/tide.piano) | 夜想曲、旋律の山、控えめな内声、余韻を残す踏み替え |
| [最終便のあとで](examples/tram.piano) | シャッフル、裏拍の軽重、ペダルを外して歩く低音 |
| [糸車](examples/spindle.piano) | 二声の強弱を交代させ、節目にだけ浅くペダルを加える |

**ペダルを試す**　左手の音を押したまま V を押し、V だけを残して別の音を弾くと、最初の音だけが伸びます。Space は全踏み、B はハーフ、C はソフトです。画面のバーをドラッグして深さを調整できます。Esc で全音停止です。

**ステレオで聴き比べる**　「残響」を左端の 0% にすると室内反射を切れます。中央の 100% では近くで聴く響き、右半分ではホールの余韻が次第に加わります。「光の綾」の旋律と左手のつながりを 100% と 150% で比べてみてください。[音の広がりと残響の測定](docs/room.md)

## GPT に依頼する

このディレクトリでファイルの編集とコマンド実行ができる GPT 環境を使います。例えば「雨上がりのホームを別名で改訂して。9〜12 小節の低音を少し弱めて、最後の4小節は今のまま。変更前後の区間 RMS を比べ、試聴できる WAV と MIDI を作って」と依頼できます。

[楽譜仕様](docs/score.md) と [連携と制作例](docs/composition.md) を GPT に伝えると、生成したファイルを次のコマンドで扱えます。自然言語を解釈するのは外側の GPT です。アプリから LLM への API 呼び出しはありません。

~~~powershell
.\atelier.exe check examples\platform.piano
.\atelier.exe notes examples\prism.piano
.\atelier.exe velocity examples\prism.piano inner.piano 3=76
.\atelier.exe analyze examples\platform.piano
.\atelier.exe play examples\platform.piano
.\atelier.exe midi examples\platform.piano my-take.mid
.\atelier.exe render examples\platform.piano my-take.wav
~~~

## ソースからビルド

開発と研究は `main` に集約しています。配布時のソースはタグ [v0.6.0](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.6.0) と [v0.7.0-beta.1](https://github.com/Mugen-Ibi/Piano-Physical-Sound/tree/v0.7.0-beta.1) から取得できます。[ベータ版の再現手順](docs/distribution-07.md)・[検証記録](docs/validation-0.7.md)・[研究の現在地](docs/RESUME.md)。

CMake 3.24 以上と、MSVC の x64 C++ ビルドツール、Windows SDK が必要です。今回の確認環境は CMake 4.5.2、Visual Studio 18 2026 Build Tools、MSVC 19.52、Windows SDK 10.0.26100.0。CMake と Visual Studio ジェネレーターは互いに対応する組合せを使います。追加パッケージの取得はありません。

~~~powershell
cmake -S . -B build -A x64
cmake --build build --config Release -j 8
ctest --test-dir build -C Release --output-on-failure
cmake --install build --config Release --component Runtime --prefix build/installed
.\build\installed\Piano.exe examples\tide.piano
~~~

このインストールは実行ファイルと譜面だけです。WAV と MIDI 付きの ZIP には[配布手順](docs/distribution-07.md)を使います。開発中は build/Release/atelier.exe または build/Release/Piano.exe を直接使用できます。build を作成した場所で上記の CLI 例を実行する場合は実行ファイルのパスを変更してください。Python 3.10 以上が検出されると標準ライブラリだけで CLI と全楽曲の統合試験も走ります。実録音との比較には NumPy と SciPy を使い、別個体の FLAC の取得・解析時だけ SoundFile も使用します。

## 文書

- [0.6.0 の弦の改良、《月光》の改訂、全曲比較と再生試験](docs/validation-0.6.md)
- [0.5.0 の実録音との比較、聴き比べ、GPU・演奏負荷、8曲の検査](docs/validation-0.5.md)
- [0.5.0 の音響モデル、ステレオ、試験手順](docs/grand.md)
- [響板の物理計算と GPU 測定](docs/plate.md)と[リアルタイム畳み込み](docs/radiation.md)
- [コンサートグランド実録音の出典](docs/reference-d.md)と[Steinway D の演奏との比較](docs/ensemble.md)
- [0.4.0 の1音ごとの強弱編集、実録音との比較と試聴](docs/velocity.md)
- [0.3.0 の演奏例、ペダルの数式、測定と比較試聴](docs/expression.md)
- [演奏、機器設定、負荷と遅延](docs/windows.md)
- [構成、採用技術、外部依存、ライセンス、保守](docs/architecture.md)
- [ハンマーと弦の接触、数値解法、駒・響板・共鳴](docs/model.md)
- [楽譜の文法、検証と MIDI の扱い](docs/score.md)
- [GPT からの操作、作曲・評価・改訂](docs/composition.md)
- [5拍子の曲の改訂記録](docs/platform.md)
- [実録音の取得と測定、ブラインド試聴方法](docs/acoustics.md)
- [0.2.0 の音質・性能と試聴](docs/sound-0.2.md)
- [0.1.0 の総合評価と未検証項目](docs/results.md)
