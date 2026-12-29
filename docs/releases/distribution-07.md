# Atelier 0.7.0-beta.1 の配布手順

Windows 11 x64 用。アプリの実行と、ここで配布物を用意する作業に必要な環境は異なる。試奏する場合は ZIP 内の README と [操作ガイド](../../distribution/windows/MANUAL.md) を参照。

## 公開タグから作る

このページは公開時点の再現用。現在の `main` から作成する場合は[開発版の配布手順](../../distribution/README.md)を使う。以下では当時の `tools/` と `tests/` が揃った作業ツリーをタグから別に展開し、元の作業場所でコマンドを実行する。

Git 管理下のソース一式、CMake 3.24 以上、対応する Visual Studio の C++・Windows SDK、64 bit Python 3.13 を使用。配布時のパッケージは [Windows 用の固定リスト](../../research/requirements-win-py313.txt)。外部の楽譜、録音、GPU、オーディオ機器は不要。

~~~powershell
$commit = git rev-parse 'v0.7.0-beta.1^{commit}'
git worktree add --detach artifacts/beta-src $commit
uv venv --python 3.13 artifacts/kit-env
$py = (Resolve-Path artifacts/kit-env/Scripts/python.exe).Path
uv pip install --python $py -r artifacts/beta-src/research/requirements-win-py313.txt
& $py -B -X utf8 artifacts/beta-src/tools/build_kit.py artifacts/kit-a --ref $commit -j 6
~~~

再現時の `$commit` は配布物の `VERSION.txt` の Source 行に記された40文字を指定し、同じコミットのスクリプトを使う。既定のジェネレーターは Visual Studio 18 2026。別の対応組合せでは `--generator` で指定。実行前の未コミット差分は入らない。出力ディレクトリは未使用の名前に限る。

1. ソースを git archive で ZIP 化して専用ディレクトリへ展開。CMake で Release x64、アプリ、静的・共有 API、試験を有効にする。ベンチマークは外す。
2. `Runtime` だけを配置。CTest で CLI、9曲の MIDI と WAV、音響、数値、キュー、スコア、編集と GUI レイアウトを検査。`ATELIER_KEEP_RECORDINGS=1` はこの新規ビルド内の CTest にだけ設定し、検査したファイルをそのまま使う。通常の開発試験は一時ファイルに書く。
3. DLL と配布用 CLI を指定して Python の `*_analysis.py` を実行。別途ホール版だけを `--room 155` で書き出す。Windows のインストール先に依存しない。音声機器を開く試験はこの処理には入れない。
4. 収録物を固定リストと照合。実行ファイル2、譜面9、WAV 10、MIDI 9、案内4、版と照合情報2の計36ファイル。ソースと結果の ZIP およびそれぞれの SHA-256、実行記録 `receipt.json`、各段階のログ、`signals.json`、`ctest.xml` を残す。比較用の試作・外部データは製品 ZIP に入らない。
5. 同じ手順を別の未使用ディレクトリに対して実行し、ファイルごとのハッシュと ZIP を比較できる。異なる CPU 実装、コンパイラー、SDK、圧縮ライブラリでのバイト一致は要求しない。通常再生と WAV での相違には待機中の機構音の状態、機器レート、末尾フェード、量子化がある。

`Atelier-src-*.zip` は対応する Git ツリーの保存用であり、公開用の試聴 ZIP とは分ける。Git なしでビルドする場合は解凍した `Atelier-src` 直下で [タグ当時の CMake 手順](https://github.com/Mugen-Ibi/Piano-Physical-Sound/blob/v0.7.0-beta.1/README.md#ソースからビルド) を使う。

## 展開後の確認

作成したローカルキットの展開試験には次を使う。信頼できる手元のビルドに限る。ZIP の収録物を検証後に、新規ディレクトリに展開したプログラムを実行する。全曲の MIDI と譜面、今回の聴取に使った原音との一致、Echo の再書出しを確認する。異なる実装で出力バイトが違う場合はエラーとして止め、別途差異を調べる。

~~~powershell
& $py -B -X utf8 artifacts/beta-src/tools/check_kit.py artifacts/kit-a "artifacts/試奏 A" --device
~~~

音声機器が利用できない場合は `--device` を省略し、GUI の実行・再生を未確認として扱う。手動で行う場合は ZIP と同じフォルダーで `Get-FileHash -Algorithm SHA256` により ZIP のハッシュを確認し、既存の展開先に重ねず展開する。以下を展開した `Atelier` で実行。出力先には新しい名前を使う。

~~~powershell
.\atelier.exe --version
.\atelier.exe check examples\echo.piano
.\atelier.exe midi examples\echo.piano check.mid
.\atelier.exe render examples\echo.piano check.wav
(Get-FileHash check.wav).Hash -eq (Get-FileHash Recordings\echo.wav).Hash
(Get-FileHash check.mid).Hash -eq (Get-FileHash Recordings\echo.mid).Hash
(Start-Process .\Piano.exe -ArgumentList '--check-playback "examples\moonlight-iii.piano" "examples\touch.piano"' -WindowStyle Hidden -Wait -PassThru).ExitCode
~~~

最後は Windows の既定音声機器を開く任意試験。非表示の実ウィンドウの描画・操作処理、実際に合成したバッファー、位置と交替時のペダル状態を検査し、WASAPI には無音を返す。終了コードは [操作ガイド](../../distribution/windows/MANUAL.md) を参照。通常のウィンドウを目で観察する試験、実出音と物理遅延の測定は別途行う。
