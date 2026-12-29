# Atelier　0.8.0-dev.1

鍵盤の動きから音を作る、Windows x64 用のピアノです。

**まず聴く**　ZIP をフォルダーにすべて展開し、`Recordings` にある WAV を開いてください。アプリを起動しなくても聴けます。《月光》は約6分55秒です。通常版と、同じ演奏に部屋の響きを多めに加えたホール版があります。

**弦とハンマーを追う**　`Piano.exe` を開き、「楽曲を開く」から `examples/moonlight-iii.piano` を選びます。Enter で再生して F4 を押してください。緑に光る弦をクリックすると1鍵の動きに集中できます。F5 で断面のスロー表示と打弦同期を切り替えます。全体図と音は演奏の速さのままです。

**ペダルの違いを見る**　`examples/inside.piano` を開き、F4 で内部を表示します。鍵盤の C3 を右クリックしてから Enter で再生します。最初の3音はどれも中央のドです。弾いていない C3 の弦が青く揺れる様子と、ダンパーの開きに注目してください。F7 で共鳴の表示を切り替えられます。F6 ではハンマーが弦に加えた力を2回分重ねて比べられます。

**余韻を調べる**　再生中に Enter で止め、別の弦を選ぶと、離鍵後も振動が残っている様子を観察できます。そのまま Enter を押すと余韻の続きから再開します。位置を移動した場合や手弾きに切り替えた場合の動作は[操作ガイド](MANUAL.md)を参照してください。

**自分で弾く**　`Piano.exe` を開き、画面下の鍵盤を手前・奥で弾き分けてみてください。PC キーボードで弾くなら A が中央のドです。Windows 11 x64 向けです。インストール、専用 GPU、ネット接続、アカウントは不要です。実行ファイルは未署名です。入手元と配布された SHA-256 を確認してください。

**演奏を変える**　「楽曲を開く」から `examples` の同名の譜面を選び、Enter で再生します。ピアノロールで音を右クリックして、1音だけ強さを変えてみてください。Ctrl + S で別名保存、Ctrl + W で WAV に書き出せます。詳しくは [操作ガイド](MANUAL.md) をご覧ください。

## 10曲の聴きどころ

|ファイル名|聴きどころ|
|---|---|
|[moonlight-iii](Recordings/moonlight-iii.wav)　ベートーヴェン《月光》第3楽章|急速な分散和音の到達点、左手が歌い出す展開部、トリルの後の静かな低音。部屋の響きの違いは[ホール版](Recordings/moonlight-iii-hall.wav)で聴けます。|
|[echo](Recordings/echo.wav)　石段のこだま|最初に低音を残したまま同じ鍵を強く、続けて弱く弾きます。途中で呼びかける手と答える手が入れ替わります。|
|[inside](Recordings/inside.wav)　弦から弦へ|ペダルを変えながら同じドを弾く、28秒の観察用練習です。|
|[platform](Recordings/platform.wav)　雨上がりのホーム|低音を残したまま、5拍を3拍と2拍に分けて進みます。|
|[prism](Recordings/prism.wav)　光の綾|和音の一番上の声から、和音の中と左手へ旋律が移ります。|
|[spindle](Recordings/spindle.wav)　糸車|二声が交互に前へ出ます。回転が途切れないまま役割が入れ替わるところが目印です。|
|[steps](Recordings/steps.wav)　雫の階段|最高鍵 C8 の一打と、ソフトペダルを使って遠くに戻る高音。|
|[tide](Recordings/tide.wav)　引き潮の灯|三拍子の旋律が高く上り、ひと息置いたあと、伴奏に支えられて静かに戻ります。|
|[touch](Recordings/touch.wav)　タッチの聴き比べ|ド・ミ・ソの和音を均等、ソ、ミ、ドの順に強調。次は中央のドを5段階で。|
|[tram](Recordings/tram.wav)　最終便のあとで|裏拍の弾み、一度足を止めるような和音、そこから歩き始める低音。|

## ファイルと動作確認

- `examples/*.piano` は編集できる譜面です。`Recordings/*.mid` は同じ演奏の MIDI です。別の楽器で再生すると音色やペダルの効き方が変わります。
- WAV は 48 kHz、24 bit PCM、ステレオです。ホール版は `--room 155` で生成しました。残響以外の設定と譜面は同じです。
- `atelier.exe` はコマンドライン版です。このフォルダーで PowerShell を開き、次を実行できます。入出力は今いるフォルダー以下に限ります。保存先に未使用のファイル名を指定してください。

~~~powershell
.\atelier.exe --version
.\atelier.exe check examples\echo.piano
.\atelier.exe render examples\echo.piano my-echo.wav
.\atelier.exe midi examples\echo.piano my-echo.mid
~~~

[変更点と制約](CHANGELOG.md) ・ [利用条件と出典](NOTICES.md) ・ [版とソースの記録](VERSION.txt) ・ [内容の照合用ハッシュ](SHA256SUMS.txt)
