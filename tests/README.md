# 製品の回帰テスト

[GitHub Actions](../.github/workflows/verify.yml) は main への変更と PR で Windows x64 のアプリ・全曲書き出し・展開後の譜面読み込み、Linux x64 の音源と C ABI を検査します。WASAPI 機器や実際のウィンドウはローカルで検証します。公開操作は含みません。

リポジトリ直下から実行します。ルートの CMake 設定と `engine/`、`applications/`、`examples/`、`tests/` で完結します。Windows x64 で Python 3.10 以上が検出されると、標準ライブラリを使う CLI と全曲のテストも有効になります。

~~~powershell
cmake --preset verify
cmake --build --preset verify -j 6
ctest --preset verify -j 4
~~~

- [CMakeLists.txt](CMakeLists.txt) が CTest の一覧です。音源、C API、楽譜、セッション、画面レイアウト、再生キューを検査します。[sdk/](sdk) は別プロジェクトからの組み込み例です。
- [integration.py](integration.py) は CLI の入出力、[repertoire.py](repertoire.py) は譜面と MIDI、ステレオ WAV を検査します。《月光》の譜面照合には [moonlight_audit.py](moonlight_audit.py) を使います。
- [host_continuity.cpp](host_continuity.cpp) は Windows の実際のホスト処理で、一時停止を挟んだ波形と連続再生の一致、実演への切替、シークと自然終了を検査します。[検証範囲と再現手順](host_continuity.md)
- [mechanism.cpp](mechanism.cpp) は合成結果が観察の有無で一致すること、打弦・ペダル・消音の動作を確認します。Windows の実行画面と描画負荷は[内部表示の確認方法](desktop_probe.md)を参照してください。
- 分析テストは [research/tests/](../research/tests) にあります。[研究用の手順](../research/README.md#分析テストを実行する)で DLL と CLI を指定します。

過去の計測で参照する [first_block.cpp](first_block.cpp) と [first_block_edges.cpp](first_block_edges.cpp) は再現用のパスを維持しています。[初回ブロックの計測](../docs/rd07/first-block.md)で使うファイルで、通常の CTest には含まれません。
