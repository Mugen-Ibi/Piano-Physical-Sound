# Windows 版の配布

[windows/](windows) には ZIP に同梱する操作ガイド、変更点、出典、README があります。ここでの作業はローカルでの作成と検査までです。

| 目的 | 手順 |
| --- | --- |
| GUI、CLI、同梱譜面だけを使う | [製品ビルド](../README.md#ソースからビルド) |
| 現在のコミットで Windows ZIP を検査する | 下記の [build_kit.py](build_kit.py) と [check_kit.py](check_kit.py) |
| 0.12.0 の確認 | [同じ鍵の弦の干渉と低音のタイ](../docs/releases/validation-0.12.md)・[譜面と録音のハッシュ](masters/0.12.0.json) |
| 0.11.0 の確認 | [余韻付き再生と操作](../docs/releases/validation-0.11.md)・[譜面と録音のハッシュ](masters/0.11.0.json) |
| 0.10.0 の確認 | [見どころと構成](../docs/releases/validation-0.10.md)・[譜面と録音のハッシュ](masters/0.10.0.json) |
| 0.9.0 の確認 | [履歴、MIDI、共鳴弦](../docs/releases/validation-0.9.md)・[譜面と録音のハッシュ](masters/0.9.0.json) |
| 0.8.0 の10曲と操作を検証する | [打弦力、共鳴と MIDI](../docs/releases/validation-0.8.md)・[譜面と録音のハッシュ](masters/0.8.0.json) |
| 0.7.0 の検証に使った版を再現する | [正式版の再現と比較](../docs/releases/validation-0.7-stable.md)・[譜面と録音のハッシュ](masters/0.7.0.json) |
| 公開済みの 0.7.0-beta.1 を再現する | [タグのソースと当時の作成手順](../docs/releases/distribution-07.md)・[検証記録](../docs/releases/validation-0.7.md) |

## 実行ファイルの照合

Windows の [CI](../.github/workflows/verify.yml) は、テスト前に [両 EXE の SHA-256](verify_executables.ps1) とソースのコミットを `Atelier-SHA256` の行に出力します。MSVC では無名名前空間の型名にソースの絶対パスが影響し、通常の CI と配布ビルドで値が変わります。

配布用のビルドではリポジトリを `D:/Work/Experiments/Piano-Physical-Sound` に置き、出力先を例として `artifacts/v80kit` にします。Actions の手動実行で同じコミットを選び、`kit` に `v80kit` と入力すると、[配布時と同じ場所にソースを展開](hosted_rebuild.ps1)する専用ジョブが走ります。公開前に、このジョブの出力、`receipt.json` の `files`、展開した ZIP の3点を照合します。コンパイラーや SDK の版が変わると値が変わる場合があります。差があれば原因を確認します。

手動実行で `verify_07` を選ぶと、0.7.0 と 0.7.0-beta.2 のコミットも別の Windows ランナーでビルドし、公開 ZIP の両 EXE と照合します。SDK は配布時の 10.0.26100.0 を指定します。差が出たら `python -B distribution/windows_identity.py artifacts/v80kit/Atelier-src/build` で得たコンパイラー、ライブラリ、各セクションの SHA-256 を `Atelier-tools` と `Atelier-sections` の行と比較します。判定には両 EXE 全体の値を使います。

上の旧2版では、同じビルドツールでも無名名前空間にある型の識別子が変わり、完全一致の検査に失敗した例があります。`python -I -B distribution/oldkit_ranges.py 展開先/Atelier` で出る `Atelier-ranges` を同じ版のジョブと比べてください。PE の日時欄と再現ビルド情報、型名内の識別子、残る全区間の位置とハッシュを記録します。差の範囲を調べるための旧版専用の診断です。区間が一致してもファイルの一致とは扱いません。

検査はバイナリをアップロードしません。ホストの Defender が利用可能な場合のみファイルをスキャンします。`unavailable` は未実施です。ハッシュの一致は同じ内容であることを示すもので、ファイル自体の安全性を保証しません。

## 開発版の ZIP を作る

Windows x64、Visual Studio 18 2026 の C++ ビルドツール、Windows SDK、CMake と [Python 3.13 の研究環境](../research/README.md#分析テストを実行する)を使います。リポジトリ直下で実行してください。出力先には毎回新しい名前を使います。

~~~powershell
$py = (Resolve-Path artifacts/research-env/Scripts/python.exe).Path
& $py -B -X utf8 distribution/build_kit.py artifacts/kit-current --ref HEAD -j 6
& $py -B -X utf8 distribution/check_kit.py artifacts/kit-current artifacts/check-current
~~~

1. 作成スクリプトが Git から指定コミットを切り出し、別の作業フォルダーでビルドします。未コミットの変更は含まれません。
2. 製品の CTest と `research/tests/` の分析テストを実行し、11曲の譜面・MIDI、12点の WAV、実行ファイル、同梱文書と照合情報をまとめます。ZIP と同じ場所に `receipt.json` とログが残ります。
3. 検査スクリプトが ZIP を展開し、ファイル一覧、版、譜面と MIDI の対応、音声のハッシュを照合します。既定ではオーディオ機器を開きません。

0.7.0-beta.1 は [DEMO07 の確定音源](../research/measurements/demo07) を参照します。以降は [masters/](masters) の版別 SHA-256 で、譜面、MIDI、ホール版を含む WAV を検証します。0.7 系は9曲28点、0.8〜0.12 系は10曲31点、0.13 系は11曲34点です。未登録の版、項目の欠落、1点でも一致しない場合は検証に失敗します。譜面は Git アーカイブの LF と照合します。

新しい版では、配布用ビルドとは別に、候補の CLI から全曲を頭から書き出して内容を確認します。この独立した書き出しのハッシュを版別に固定してから、配布対象のコミットを作ります。検査対象の ZIP から期待値を作らないでください。デバイスを使って無音で確認する場合は `check_kit.py` に `--device` を付けます。
