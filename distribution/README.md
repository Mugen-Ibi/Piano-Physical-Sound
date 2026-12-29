# Windows 版の配布

[windows/](windows) には ZIP に同梱する操作ガイド、変更点、出典、README があります。ここでの作業はローカルでの作成と検査までです。

| 目的 | 手順 |
| --- | --- |
| GUI、CLI、同梱譜面だけを使う | [製品ビルド](../README.md#ソースからビルド) |
| 現在のコミットで Windows ZIP を検査する | 下記の [build_kit.py](build_kit.py) と [check_kit.py](check_kit.py) |
| 公開済みの 0.7.0-beta.1 を再現する | [タグのソースと当時の作成手順](../docs/releases/distribution-07.md)・[検証記録](../docs/releases/validation-0.7.md) |

## 開発版の ZIP を作る

Windows x64、Visual Studio 18 2026 の C++ ビルドツール、Windows SDK、CMake と [Python 3.13 の研究環境](../research/README.md#分析テストを実行する)を使います。リポジトリ直下で実行してください。出力先には毎回新しい名前を使います。

~~~powershell
$py = (Resolve-Path artifacts/research-env/Scripts/python.exe).Path
& $py -B -X utf8 distribution/build_kit.py artifacts/kit-current --ref HEAD -j 6
& $py -B -X utf8 distribution/check_kit.py artifacts/kit-current artifacts/check-current
~~~

1. 作成スクリプトが Git から指定コミットを切り出し、別の作業フォルダーでビルドします。未コミットの変更は含まれません。
2. 製品の CTest と `research/tests/` の分析テストを実行し、9曲の譜面・MIDI、10点の WAV、実行ファイル、同梱文書と照合情報をまとめます。ZIP と同じ場所に `receipt.json` とログが残ります。
3. 検査スクリプトが ZIP を展開し、ファイル一覧、版、譜面と MIDI の対応、音声のハッシュを照合します。既定ではオーディオ機器を開きません。

この検査の比較対象は [DEMO07 の確定音源](../research/measurements/demo07) です。音を変えた場合は差分の確認が必要です。既存の測定記録や公開物は保存し、新しい候補には別の記録を残します。
