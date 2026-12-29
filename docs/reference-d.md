# コンサートグランドとの比較に使う録音

目標機種は [Steinway & Sons D-274](https://eu.steinway.com/en/pianos/grand-pianos/d-274)。録音条件と確かめられる内容が異なるため、以下の3組を別々に扱う。**機種を論文で特定できるのは PCD の R4**。3組の平均を「Steinway D との距離」とする根拠はない。

|識別子|比較できる内容|主な制約|
|---|---|---|
|PCD R4|Steinway D の実演。協奏曲のピアノ独奏トラックで多声音の音色、左右の広がりや時間変化を比べる|収録後の編集あり。演奏の打鍵速度とペダルの真値は得られない|
|Plath D1|Steinway のコンサートグランドを全88鍵、同じ条件で測定。強打時の倍音、減衰、非調和性、左右差を比べる|型番の確証なし。強奏のみ、蓋を外した無響室収録|
|jh|「Studio Steinway D」として公開された単音の2層。同じ鍵のスペクトル変化を補足的に調べる|機種、録音過程、編集、強弱の校正が不明。実機同等の証拠から除外|

## 再現方法

[従来の測定環境](acoustics.md)と同じ Python、NumPy、SciPy を使用。動作確認は Python 3.13.14、NumPy 2.4.6、SciPy 1.17.1。外部の音源、サンプラー、DAW は起動しない。参照データは研究用のローカル測定に限定し、Git と配布物から除外する。演奏、合成、書き出し、通常のテスト、GPT 連携には一切不要。

以下はそれぞれ独立して実行できる。初回は配布元の条件を確認してから対象を選ぶ。取得先は [reference_d.py](../research/tools/reference_d.py) に固定している。

~~~powershell
python research/tools/reference_d.py pcd --fetch
python research/tools/reference_d.py plath --fetch
python research/tools/reference_d.py jh --fetch
~~~

保存先は `build-grand/ref/`。各コレクションの同名 CSV にファイルの SHA-256 と検査結果を出力する。再実行時に `--fetch` を省くと手元のデータだけを検査して WAV と一覧を再生成する。PCD の WAV・CSV・MIDI は保存した原本を検査する。通信が中断した場合は同じ取得コマンドで不足分を補える。

PCD と Plath は ZIP 末尾の SHA-256 を照合し、HTTP Range で必要な箇所だけを読む。読み出す各メンバーの名前、展開サイズ、CRC を検査し、選択したファイル群を名前順に連結した SHA-256 も固定値と照合する。jh はコンテナ全体の SHA-256 を照合する。配布元の変更や破損を検出した場合は、その測定値を使わず、版・ライセンス・内容と参照先を再確認する。全取得時の保存量はおよそ 760 MB。

単音の比較例を示す。実行ファイルのパスは使用する Release ビルドに合わせる。ベロシティの数値は比較用の仮定であり、実測したハンマー速度への換算精度を保証しない。

~~~powershell
python research/tools/grand.py build/Release/atelier.exe --reference build-grand/ref/plath --layers f=102 --out build-grand/plath.json
python research/tools/grand.py build/Release/atelier.exe --reference build-grand/ref/jh --layers p=42 m=76 --out build-grand/jh.json
~~~

## PCD 2.0.1 の R4

Yigitcan Özer ほか [Piano Concerto Dataset](https://www.audiolabs-erlangen.de/resources/MIR/PCD/) の [公開 ZIP](https://www.audiolabs-erlangen.de/resources/MIR/PCD/PCD_2.0.1.zip) から、`metadata.csv` が R4 と記録する区間を抽出した。[論文](https://www.audiolabs-erlangen.de/content/resources/MIR/00_PCD_AudioLabs/2023_OezerSALSM_PianoConcertoDataset_TISMIR_ePrint.pdf) の表3が R4 を Bilkent University の Saygun Concert Hall、使用ピアノを Steinway D と明記している。§4.1 は演奏者が Creative Commons のもとで研究用公開に同意したと述べ、§5 に公開目的がある。論文自体の CC BY 4.0 を録音・編曲・注釈の再配布許諾とは解釈しない。ここでは公開済みのピアノ部分とその楽譜注釈を個人的な音響研究にのみ利用し、伴奏や混合音声のトラックは使用しない。

§4.4、§4.6 によるとマイクはピアノの湾曲部付近に配置した Schoeps MK4 のステレオペアで、概ね ORTF 配置。録音後にテイク編集、EQ、必要に応じてノイズ低減を行っている。人工残響を加えていない `_P.wav` のみを用いる。これはホール本来の反射を含む。各区間はステレオ PCM16、44.1 kHz、12秒。8作曲家から10区間、計120秒。演奏者は YO が Yigitcan Özer、ES が Emre Şen。

|pcd_id|作品と小節|演奏者|
|---|---|---|
|5、7|バッハ BWV 1056 第1楽章 1–8、47–54|YO|
|18、22|ベートーヴェン Op.19 第1楽章 95–102、Op.37 第1楽章 124–130|ES|
|27|ショパン Op.21 第3楽章 3–16|ES|
|32|グリーグ Op.16 第1楽章 27–30|ES|
|45|モーツァルト K.467 第2楽章 24–26|YO|
|66|ラフマニノフ Op.30 第1楽章 3–8|ES|
|73|シューマン Op.54 第1楽章 19–24|ES|
|78|チャイコフスキー Op.23 第1楽章 7–13|ES|

`pcd/<pcd_id>.wav`、`.csv`、`.mid` はそれぞれ元の `_P.wav`、`_P_sync.csv`、`_P_sync.mid` のバイト列をそのまま保存したもの。[注釈の論文 §3.1](https://audiolabs-erlangen.de/content/05_fau/professor/00_mueller/03_publications/2024_OezerBASM_NoteEvalSDR_ISMIR.pdf#page=3) は、手入力した楽譜を録音に同期し、発音時刻の精度を20–40 ms と見積もっている。CSV は開始秒、終了秒、MIDI 音高、ベロシティ、楽器をセミコロンで区切る。選択した1,043音は MIDI 25–104、ベロシティ 49–127。7、45、78 番は全音 80、66 番は全音 49。終端が12秒を越える注釈が7音あり、最長で約29 ms はみ出す。

[多声音の比較手順](acoustics/ensemble.md)に従い、重なる12秒以内で前の小節から残る音、注釈のずれ、ペダルの不明分を考慮する。ベロシティを変更した場合は条件を記録する。波形のサンプル単位の一致や、奏者の打鍵を正しく再現したかの判定には使えない。

## Plath の単音

Niko Plath, [Influence of Playing on the Tonal Characteristics of a Concert Piano – Dataset](https://zenodo.org/records/3271370)（2019、[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)）。[研究論文 §3](https://pub.dega-akustik.de/ISMA2019/data/articles/000005.pdf) がコンサートグランドと収録条件を記載し、[公開写真 IMG_0003.JPG](https://zenodo.org/records/3271370/files/IMG_0003.JPG) のフレームに STEINWAY の刻印が見える。[博士論文](https://ediss.sub.uni-hamburg.de/bitstream/ediss/6308/1/Dissertation.pdf) の Nomenclature と §9.1 によると D1 は個体識別子で、調律の指定値は A4 = 442 Hz。これだけで型番 D-274 と断定しない。

約1年間の演奏会使用後の `PROD08` から、各鍵で5テイク中の先頭 `M0000` を機械的に選択した。例として C4 は `D1_PROD08_40_0000_M0000.csv`。鍵番号に20を足すと MIDI 番号になる。無響室で大屋根を外し、演奏者位置のダミーヘッド HSU 3.2 で測定。力センサー付きの打撃ハンマーで鍵を押し、強奏として記録している。鍵に加えた力はハンマーの弦への衝突速度と異なる。テイク間変動は今回の抽出では評価できない。

元の時刻、力、駒の加速度、左右の音圧を含む CSV の圧縮データを `source/<midi>.bin` に保存。左右の音圧を一律16 Pa で割り、`plath/<midi>-f.wav` にステレオ float32 で保存した。ゲインは全鍵共通。サンプルレートは50 kHz、262,144フレームで、力センサーのトリガー前102.4 ms を含む。トリガーと音響の発音位置にはずれがあるため、発音時刻を波形から検出する。

取得した88鍵で力の正のピークは16.51–34.68 N、左右の音圧絶対値のピークは0.542–3.839 Pa。既存の [部分音推定](../research/tools/acoustics.py) で得た A4 は442.36 Hz、全鍵の推定値は A4 = 440 Hz の平均律から −10.25〜+40.56 cent の範囲。高域などで基本音しか検出できない例もある。各 WAV の照合値と推定に使った部分音数を `plath.csv` に残す。

## jh の補助資料

[Ivoria のクレジット](https://ivoria-piano.app/en/credits.html) が配布する jh 作 [Studio Steinway D](https://ivoria-piano.app/assets/steinway.sf2)（[Free Art License 1.3](https://artlibre.org/licence/lal/en/)）。`smpl` の PCM を `shdr` に従い左右に組み直し、ステレオ PCM16、44.1 kHz の WAV とした。プリセット、フィルター、ループを一切適用せず、ピッチやゲインを変えていない。名前の音名とオクターブに従って並べ、88鍵の範囲外を除いた。MIDI 22 から106まで偶数鍵43個に `p` と `m` の2層、計86ファイルが `jh/<midi>-<layer>.wav` になる。推定音高は A4 = 440 Hz の平均律から −24.22〜+47.67 cent。ピークが両層で近く、各音の長さも約1.2〜4.1秒と短い。強弱幅、長時間の減衰、調律の正しさの基準には採用しない。
