# Windows の内部表示を確認する

`desktop_probe` は配布対象外の検証用コマンドです。既定の WASAPI 出力をサイレント指定で開き、曲頭から実時間で再生します。使用可能な音声出力が必要です。スピーカーには音を出さず、デバイスの音量やミュート設定も変更しません。

リポジトリ直下で実行します。

```powershell
cmake --preset verify
cmake --build build-verify --config Release --target desktop_probe Piano layout_test -j 5
ctest --test-dir build-verify -C Release -R '^layout$' --output-on-failure

$probe = 'build-verify/Release/desktop_probe.exe'
$score = 'examples/moonlight-iii.piano'
& $probe $score 2.75 build-verify/interior.png
& $probe $score 2.75 build-verify/inspect.png 76 1680 1000
& $probe $score 1 --bench 0 1180 710
& $probe $score 1 --bench 0 1920 1080
```

引数は譜面、曲頭からの秒数、新規 PNG パスまたは `--bench`、固定する MIDI 番号、幅、高さの順です。音の指定は省略または 0 で自動追従、21〜108 で固定します。既定の画像サイズは 1680 × 1000 です。PNG の上書きはしません。

- 静止画は指定時刻を過ぎた最初の観測を、製品と同じ Direct2D 描画関数で WIC ビットマップに出力します。実際の再生位置、選択音、打鍵・接触からの秒数、初速、ダンパーの開度、ペダル値が標準出力に出ます。再生位置とメーター、負荷表示、自動追従の音はデバイスや描画タイミングによって変動します。
- 動きの確認には同じ鍵に固定し、異なる秒数で別ファイルを作ります。弦の振動量は音源のモードから求めた包絡です。図の振動数と振幅、鍵盤やレバーの軌道、打弦前後の所要時間は見やすく調整しています。離鍵直後の短い間は断面の復帰動作が数値より遅れて見えます。F6 以上にはダンパーがなく、離鍵後も弦が自然に減衰します。
- 計測は非表示ウィンドウで 5 回の予備描画を行い、続く 90 回を最短 33 ms 間隔で測ります。区間として UI スレッドの平均 CPU 時間と、状態取得から描画終了までの経過時間の中央値、95 パーセンタイル、最大値をミリ秒で示します。経過時間には表示同期の待ちも含まれます。音声処理の期限超過は計測区間での増分、入力欠落は起動後の合計です。可視ウィンドウの実表示フレームレートは測定していません。
- 製品本体の `Piano.exe --check-playback` では通常画面の検査に続けて、段階 7 で内部表示と PC 打鍵、ソステヌート、ソフト、模擬 MIDI 入力によるハーフペダルと高音、段階 8 で楽曲再生、シーク、編集との切り替えを確認します。

構造の参考にした [ヤマハのアクション解説](https://www.yamaha.com/en/musical_instrument_guide/piano/mechanism/mechanism003.html)、[グランドピアノのペダル](https://www.yamaha.com/en/musical_instrument_guide/piano/selection/)、[Steinway の構造資料](https://www.steinway.com/pianos/steinway/grand/model-d/)では、反復機構、ダンパーの位置、ペダルによる変化、響板やフレームの構成を確認できます。図は Atelier の弦数と消音域に合わせて描いた模式図です。
