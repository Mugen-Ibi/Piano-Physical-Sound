# 収録したピアノを替えた検証

## 目的と出典

アイオワ大学の Steinway Model B で見られた方向の変化が、別のピアノ・収録環境でも生じるかを調べる。候補版を固定してから第7版と比較する。機種間で音色が異なるので、距離の小ささだけからリアリティは判定しない。

使用したのは Alexander Holm 録音の [Salamander Grand Piano V3](https://archive.org/details/SalamanderGrandPianoV3)（[CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)）。[収録条件](https://sfzinstruments.github.io/pianos/salamander/)は Yamaha C5、弦上約12 cm の AKG C414 2本、48 kHz・24 bit。[kinwie による再マッピング版](https://github.com/sfzinstruments/SalamanderGrandPiano/tree/3382bf9496bba2486f5ab0de55a264d1dfc38404)から24個のステレオ FLAC だけを取得した。録音は変更せずにローカルに保存し、解析時にデコード、最大5秒の切り出し、ハイパス処理と発音位置の整列を行う。Git と配布物には数値とハッシュのみを含める。サンプラーの実行、録音の合成への混入、音源への組み込みは行わない。

比較する鍵は A1、F♯2、D♯3、C4、F♯4、D♯5、C6、F♯6。各鍵の弱、中、強は従来の試験と同じ MIDI ベロシティ 32、76、116 に対応し、[公開された割当表](https://github.com/sfzinstruments/SalamanderGrandPiano/blob/3382bf9496bba2486f5ab0de55a264d1dfc38404/Data/notes.txt)に従って第2、10、15層を選んだ。音程変換、音量補正、残響処理、SFZ の再生は行わない。割当は実測のハンマー速度に換算できず、録音時のゲインや各ファイルの編集処理も測定値に影響し得る。特に強弱幅の絶対値は参考値にとどめる。

## 再現方法

[従来の測定環境](acoustics.md)に加え、`--fetch` の FLAC 読み取りに限り [SoundFile](https://pypi.org/project/soundfile/) 0.14.0（BSD 3-Clause）、CFFI 2.0.0（MIT）、[libsndfile](https://libsndfile.github.io/libsndfile/) 1.2.2（LGPL）を使用した。いずれもアプリからは参照せず、同一 PCM を出力できるデコーダーに交換可能。録音の取得先を固定し、1ファイル4 MiB までに制限する。配布済みの[録音測定表](../research/measurements/acoustic-c5-reference.csv)がある場合はデコード前に SHA-256 を照合する。更新時には FLAC 読み取りライブラリのセキュリティ情報を確認し、測定値の再現性を検査する。

~~~powershell
python research/tools/second_piano.py --fetch
python research/tools/second_piano.py --run candidate --exe build/Release/atelier.exe
python research/tools/second_piano.py --report seventh candidate
~~~

集計だけなら最後のコマンドで手元の測定表を指定すればよく、録音は不要。各試行には未使用の実行名を使う。比較基準は第7版の配布用 CLI（SHA-256 `86fb098e0f9d3991f437548234d9cee578def461d19cbf254405ed7d3cdeeeae`）で生成した[第7版の測定表](../research/measurements/acoustic-c5-seventh.csv)。既存試験と重なる9件の WAV はすべてハッシュが一致した。録音約35.2 MiB と合成 WAV は `build/second/`、結果は `research/measurements/acoustic-c5-<実行名>.csv` に保存する。

## 集計の読み方

音程、重心、2 kHz 以上の比率、1秒と2.275秒の減衰、非調和性、部分音振幅、強弱幅は [acoustics.py](../research/tools/acoustics.py) と同じ定義で求める。録音の推定音程が平均律から55セントを超えて離れた場合か推定不能の場合は集計から除く。非調和性係数と各部分音は、録音とコマンドに列挙した全候補で数値が得られる組だけを用いる。別々に集計すると件数が違うことがあるため、版を比較するときは必ず同じ `--report` に列挙する。試験結果をもとに再調整したときは、以後この録音を未知の楽器として扱えない。
