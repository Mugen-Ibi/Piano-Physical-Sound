# 利用条件と出典

## Atelier

Atelier は個人での試奏・試聴向けに用意した未署名の開発版です。プロジェクトは公開ライセンスを設定していません。この配布物はソース、バイナリ、自作曲、演奏データの再配布・商用利用について、新たな許諾を与えるものではありません。利用条件の確認は [Atelier のリポジトリ](https://github.com/Mugen-Ibi/Piano-Physical-Sound) から行えます。

## 収録曲

《月光》は Ludwig van Beethoven 作曲、ピアノ・ソナタ第14番 Op.27 第2番の第3楽章です。Paul Dukas 校訂による Durand 版（1915年、版番号9327/9328）を出発点に、[Craig Stuart Sapp による Humdrum 符号化資料](https://github.com/craigsapp/beethoven-piano-sonatas/tree/2d6627b8a2b085145b2be48e640fbb993771542b) を演奏生成の入力に使用しました。[初版](https://sibleydigitalscores.lib.rochester.edu/s/sibley-digital-scores/item/470179) と Berners 1908年版に基づく照合資料も使っています。装飾音の回数、声部の強さ、テンポ、ペダルと音の長さには Atelier の演奏解釈が含まれます。譜面先頭の `docs/moonlight.md` は[ソースに含まれる校合記録](https://github.com/Mugen-Ibi/Piano-Physical-Sound/blob/a890f007b9db8fbd9e322deff75c360f3c1ca3e6/docs/moonlight.md)です。

照合資料は [Noctave の MusicXML](https://noctavepiano.com/en/sheet-music/beethoven-sonate-op27-2-3/)（[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)）と、その原入力である [Stewart Holmes / Mutopia #276](https://www.mutopiaproject.org/cgibin/piece-info.cgi?id=276)（[CC BY-SA 2.5](https://creativecommons.org/licenses/by-sa/2.5/)）です。これらは照合に限り、演奏生成には使用していません。外部の楽譜ファイルと録音は同梱していません。

ほか10曲は Atelier のために作られた作品と練習用の音型です。すべての WAV は同梱の演奏データをこの版の音源で合成しました。

## 実行環境

Microsoft の C++ ツールセットでランタイムを静的リンクしています。[Microsoft の再頒布に関する案内](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files) を参照できます。Windows の機能は OS に付属します。別の再頒布パッケージ、Python、研究用ライブラリ、外付けのサンプル音源は同梱していません。
