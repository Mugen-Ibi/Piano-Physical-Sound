# Atelier  ·  Piano Physical Sound

Windows 11 x64 用の物理モデリングピアノ。88 鍵の手弾きと、GPT が書いた演奏の両方を同じ音源で鳴らせます。DAW、サンプルライブラリ、API キーは不要です。

**実用試験版 0.3.0**　[ペダルとタッチの改良](docs/expression.md) に合わせ、4曲の演奏を作り直しました。『引き潮の灯』では、低音だけを残して内声の響きを入れ替える様子を聴けます。人による聴感評価、実物の連続ペダルと MIDI 鍵盤での応答は未確認です。

## すぐに弾く

1. ビルド済みフォルダーでは Piano.exe を起動します。インストールやアカウント登録は不要です。
2. 画面の鍵盤をクリックするか、PC の A、S、D、F でド、レ、ミ、ファを弾きます。Z / X でオクターブ移動、1〜9 で強さを選び、Shift と同時に押すとアクセントが付きます。MIDI 鍵盤は画面右上で選択します。
3. 「楽曲を開く」で examples 内の曲か手元の MIDI を開き、Enter で再生します。ロールをクリックすると曲の途中に移動します。
4. 「MIDI 保存」「WAV 保存」で読み込んだ曲を書き出します。既存ファイルには上書きしません。手弾きの録音はこの版の対象外です。

| 例 | 試せる表現 |
|---|---|
| [雨上がりのホーム](examples/platform.piano) | 5拍子の 3+2、ソステヌートで残す低音、弱音での主題の回帰 |
| [引き潮の灯](examples/tide.piano) | 夜想曲、旋律の山、控えめな内声、余韻を残す踏み替え |
| [最終便のあとで](examples/tram.piano) | シャッフル、裏拍の軽重、ペダルを外して歩く低音 |
| [糸車](examples/spindle.piano) | 二声の強弱を交代させ、節目にだけ浅くペダルを加える |

**ペダルを試す**　左手の音を押したまま V を押し、V だけを残して別の音を弾くと、最初の音だけが伸びます。Space は全踏み、B はハーフ、C はソフトです。画面のバーをドラッグして深さを調整できます。Esc で全音停止です。

## GPT に依頼する

このディレクトリでファイルの編集とコマンド実行ができる GPT 環境を使います。例えば「雨上がりのホームを別名で改訂して。9〜12 小節の低音を少し弱めて、最後の4小節は今のまま。変更前後の区間 RMS を比べ、試聴できる WAV と MIDI を作って」と依頼できます。

[楽譜仕様](docs/score.md) と [連携と制作例](docs/composition.md) を GPT に伝えると、生成したファイルを次のコマンドで扱えます。自然言語を解釈するのは外側の GPT です。アプリから LLM への API 呼び出しはありません。

~~~powershell
.\atelier.exe check examples\platform.piano
.\atelier.exe analyze examples\platform.piano
.\atelier.exe play examples\platform.piano
.\atelier.exe midi examples\platform.piano my-take.mid
.\atelier.exe render examples\platform.piano my-take.wav
~~~

## ソースからビルド

CMake 3.24 以上と、MSVC の x64 C++ ビルドツール、Windows SDK が必要です。確認環境は CMake 4.4.4、Visual Studio 18 2026 Build Tools、MSVC 19.52、Windows SDK 10.0.26100.0。CMake と Visual Studio ジェネレーターは互いに対応する組合せを使います。追加パッケージの取得はありません。

~~~powershell
cmake -S . -B build -A x64
cmake --build build --config Release -j 8
ctest --test-dir build -C Release --output-on-failure
cmake --install build --config Release --prefix dist/Atelier
.\dist\Atelier\Piano.exe examples\tide.piano
~~~

開発中は build/Release/atelier.exe または build/Release/Piano.exe を直接使用できます。build を作成した場所で上記の CLI 例を実行する場合は実行ファイルのパスを変更してください。Python 3.10 以上が検出されると標準ライブラリだけで CLI と全楽曲の統合試験も走ります。実録音との比較には NumPy と SciPy を使い、別個体の FLAC の取得・解析時だけ SoundFile も使用します。

## 文書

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
