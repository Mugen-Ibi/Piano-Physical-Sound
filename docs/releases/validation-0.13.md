# Atelier 0.13.0　鍵を離すときの表現

[指を離す速さを比べる](../guide/windows.md#指を離す速さを比べる)・[外部鍵盤](../guide/windows.md#外部鍵盤で離鍵の速さを使う)・[楽譜の指定](../guide/score.md#指を離す速さを指定する)

## 同じ強さで打つ。止め方を変える。

[24秒の映像](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/Atelier-release.mp4)を再現するには「指を離す速さ」を開き、F9 → Enter で再生する。[WAV](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/release.wav)はエンジンの出力を48 kHz・24 bitステレオで保存したもの。

- 最初の4秒は C4 の打弦力を見る。速度82で同じ長さだけ押し、離鍵値だけを64と1で交互に切り替える。
- [4秒からは履歴](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/Atelier-release.png)。値を64 → 32 → 1にすると、指を離してからダンパーが弦を押さえ切るまで19.6 → 35.9 → 64.6 ms。紫の点が全閉した時刻。
- [8秒からは連打](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/Atelier-repetition.png)。各音の間隔を40 msだけ空ける。後半の4打はダンパーが閉じる途中で再び持ち上がる。
- [12秒からはペダル](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/Atelier-pedal.png)。サステインを62と127まで踏む。紫の目盛りにはペダルに支えられた時間も含まれる。
- 16秒からは和音の一番上のソを聴く。2回目と4回目だけソからゆっくり指を離す。

手弾きでは N を押しながら離す。外部 MIDI の離鍵値の利用は歯車から有効にする。離鍵値1〜63では小さいほどゆっくり、0と64〜127は標準。値と時間の関係は推定。画面の数値はエンジン内の状態、断面は動きを見やすくした模式図。

## 音の変化と判断

[離鍵の検査](../../research/experiments/release152/README.md)ではペダルを使わず、離鍵の30〜85 ms後を比較した。標準から最も遅い戻りにすると、ダンパーのある68鍵中66鍵で0.25 dB以上大きく、中央値は +2.72 dB。短い連打やペダルのかかり方によっては差が小さい。[《月光》の15音を変えた全曲案](../../research/experiments/cantabile160/README.md)は試聴で共通の利点が見つからず、同梱の演奏譜は0.12.0のままにした。

[ダンパーとレールの接触](../../research/experiments/rail162/README.md)も修正した。ペダルを戻す時刻が1標本だけ違う場合の最大差を −66.28 から −97.85 dBFS に抑えた。実録音に対して一律に誤差を減らせたわけではない。従来の曲でもペダルを戻す箇所に差があり、《月光》通常版の全曲差分は −90.22 dBFS。

## Windows 11 x64 の検査

- product、verify、benchmarks をビルド。Windows の28試験、分析用の372試験、2構成で5曲ずつの無音切替を通過。打鍵速度1〜127、88鍵を44.1、48、96 kHzと48 kHzのソフトペダル64・127で検査し、55,880打の冒頭20 ms、20〜200 msで実効レベルの逆転なし。
- 48 kHz、480フレームの WASAPI で8、32、88鍵を鳴らしたときの平均音声負荷は5.77、11.59、23.32%。期限超過、空バッファ、起床の途切れ、非有限値は0。88鍵でリミッターの作動率0.036%。[96 kHz、64フレームの極端な連打](validation-0.7-stable.md)は引き続き余裕が少ない。
- 「指を離す速さ」の冒頭を1680 × 1000で各90回描画。ピアノロール、内部、ガイドで平均 UI CPU 時間は1回3.99、6.25、6.42 ms、音声負荷は2.84、2.83、2.81%。短い別々の試行で、小差から優劣を決めない。
- 同じ大きさで F8 の履歴を表示し《月光》を全曲再生。無音出力で414.57秒、12,437回描画。画面の更新間隔は95パーセンタイル36.65 ms、最大48.54 ms。平均 UI CPU 時間は6.97 ms、音声負荷6.65%、最大ワーキングセット55.38 MiB。期限超過、起床の途切れ、空バッファ、入力脱落、描画停止は0。
- 映像は1920 × 1080、30 fps、720枚。表示と目標時刻の絶対差は平均2.25 ms、最大20 ms。重複・累積ずれは0。静止画3枚は199、340、445フレームと一致。動画から復号した AAC は冒頭20秒を4秒ずつ照合し、全区間で相関最大の遅れは0標本、信号対誤差比は最低39.36 dB。
- 外部鍵盤で離鍵値がどう出るか、実音での入出力遅延、人の好みは未確認。[以前に保護ソフトが検知した未配布の開発用バイナリ3種類](validation-0.12.md)は使用していない。判定の原因は未確定。今回の開発機の3構成33ファイルは検査で検出なし。

## 配布物と公開後の照合

[0.13.0のコミット](https://github.com/Mugen-Ibi/Piano-Physical-Sound/commit/3933d0f672765d8c48bd72de49d476fd0b8dc2d4)から配布物を再生成し、Windows の28試験、分析の372試験を通過。[通常の CI](https://github.com/Mugen-Ibi/Piano-Physical-Sound/actions/runs/52653647801)と[配布時のパスを含む CI](https://github.com/Mugen-Ibi/Piano-Physical-Sound/actions/runs/52653662619)でも成功した。ホスト上の Windows ビルド3回で Defender の検査が完了し、両実行ファイルの SHA-256 が開発機と配布物に一致した。開発機では ZIP と2つの EXE の個別検査で検知、エラー、スキップはいずれも0。検査結果は将来の安全性を保証しない。

展開した42ファイルを確認。全11曲の楽譜を読み込み、MIDI を含む6組で曲を切り替え、無音再生に成功した。さらに《指を離す速さ》と《弦から弦へ》の MIDI への切り替えも確認した。展開版で再生成した34点のハッシュがすべて一致。《月光》で3音の強さを変えて別名保存し、32,897イベントの時刻を照合した。最大の差は譜面で0 ms、MIDI で0.0961 ms未満。

[正式版](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/tag/v0.13.0)の11点、計566,855,719バイトを公開 URL から再取得。全 SHA-256、ZIP の CRC、内部のソース版と音源を確認した。[Windows 版](https://github.com/Mugen-Ibi/Piano-Physical-Sound/releases/download/v0.13.0/Atelier-0.13.0-Windows-x64.zip)は314,366,226バイト、SHA-256 は `148c2b19386ea02309f71efd8c1c69e50f73cdb379c68ebdfb620850908d0437`。
