# B2　異なる個体・部屋での検証計画

2026-12-26 06:27 UTC。音声の解析前に記載。グランドの B1 は取得中で、まだ結果を得ていない。別の地点、異なる楽器、別のマイクで、今後の統合版がどこまで通用するかを検証する。鍵盤蓋の状態を変更した同一個体だけを独立楽器に数えない。

## 資料、権利と留保

Stefano Papetti、Federico Avanzini、Federico Fontana の [BiVib 0.9.1](https://zenodo.org/records/2573232)、[収録条件 §2](https://avanzini.di.unimi.it/downloads/publications/papetti_applsci19.pdf#page=4)。[CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/) の非営利のローカル研究に限定する。音源の配布物には収録しない。

- Zurich の Yamaha DU1A + DKC-850 アップライト、鍵盤蓋開放、奏者位置の Neumann KU 100、96 kHz 24 bit 両耳録音を対象とする。B1 のグランドと同じ録音シリーズである。楽器と部屋とマイクの効果は分離できない。両機種で電磁駆動の制約があり 12〜111 以外は一般化しない。収録時の打鍵指令値はファイル名の下限、上限は再生用の割付。アップライトは保持時間にも約17秒の制約がある。冒頭は編集済み。
- 圧縮ファイルの索引、必要な固体圧縮ブロック6〜10、CRC、WAV の識別子と一覧の整合性までを事前確認し、**対象ビルドの凍結まで波形、音響特徴や聴取は開封しない**。同じ測定場所のスピーカーから両耳までの4応答も先行の調整に使わない。別途取得した IR.7z は配布元の MD5 と整合し、SHA-256 は 97253770cbc01a942aacac74efa9fd4506b523053dd5f9953187f5afc3d80d1c。収録したインパルス応答の畳み込みを楽器の合成に使わない。
- 鍵盤の加速度記録は別セッションで、打撃直後を人手で削除している。[収録条件 §2.3](https://avanzini.di.unimi.it/downloads/publications/papetti_applsci19.pdf#page=6)から、機構の衝突時刻を復元する用途には使わない。

## 計画

B2 を参照せずに選び凍結する次の統合候補と、[F1](freeze-1.md)、開始版 539016d の3本を測る。新候補が無い場合は F1 と開始版だけで検証する。比較基準は新候補対 F1 および開始版、F1 対開始版。候補を確定する前にこの群の結果、音の試聴や分布を見ない。鍵21–108、速度12〜111を11刻み、全880件。自動除外、録音ごとのゲイン調整、個々の時刻の再整列を追加しない。解析器は B2 のパスと機種名を追加しただけで、窓・相対化・背景・再抽出と未測定時の扱いは [B1 事前決定](bivib.md) に準拠する。平均 ERB +0.15 dB、850–1050 ms または 2100–2450 ms の相対音量 +0.50 dB、同じ鍵の強弱幅の誤差 +0.50 dB を超える悪化のいずれかで警報とする。比較方向ごとに記録する。補助指標の成績で警報を取り消さない。

最初の確認後に改善へ使えば B2 も反復群になる。単音、同じ機種系列、信号処理済みの冒頭をもつ。最終聴取専用の独立収録、和音やペダルを含む検証の代替にしない。

~~~powershell
build-rd-ref/env/Scripts/python.exe research/tools/bivib.py --instrument upright --index --fetch
build-rd-ref/env/Scripts/python.exe research/tools/bivib.py --instrument upright --fetch
build-rd-ref/env/Scripts/python.exe research/tools/bivib.py --instrument upright
# 凍結後のみ
python research/tools/field_study.py build-rd06/Release/atelier.exe b2 out/rd07/b2-before --workers 3
python research/tools/field_study.py out/rd07/impact17.exe b2 out/rd07/b2-f1 --workers 3
python research/tools/field_compare.py out/rd07/b2-before out/rd07/b2-f1 --out out/rd07/b2-change.json
~~~

同じ手順で新候補の実行ファイルと保存先を指定し、3本すべてを比較する。初回のダウンロード時に gateway timeout が出た場合、範囲を分割して個別に長さと HTTP Content-Range を確認し、元の領域を復元する。別のアーカイブと同じキャッシュを共有しない。

## 不安定な回線での再開

32 MiB 区間の途中で切れた場合に限らず、[ブロック取得器](../../research/datasets/bivib_blocks.py)を利用できる。固定した資料の未取得範囲だけを列挙し、8 MiB 以下の応答について HTTP の範囲・長さとファイルサイズを確かめる。部分ファイルは位置・長さ・SHA-256 つきで保存し、再開時に照合する。断片を連結した区間だけを従来のキャッシュ名に移す。短い応答、異なる範囲、手元のキャッシュ破損は正常完了に数えない。ローカルのハッシュは配布元の同一性を保証しない。

~~~powershell
$bp = 'build-rd-ref/env/Scripts/python.exe'
& $bp -B -m research.datasets.bivib_blocks --instrument upright
& $bp -B -u -m research.datasets.bivib_blocks --instrument upright --fetch --seconds 10800 --pause out/rd07/fill-new.pause
~~~

停止用ファイルがあれば次の区間取得前に戻る。過去のログや停止ファイルは消さず、再開時には新しい名前を使う。完了後は従来の取得器で一覧・CRCを確認する。ここまでは転送と検証のみで音響評価は開始しない。
