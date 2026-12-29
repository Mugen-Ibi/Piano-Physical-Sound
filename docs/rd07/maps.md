
# M1　実機のスタッカート、連打、和音の検証

## 対象と分割

[Emiya・Badeau・David の MAPS](https://adasp.telecom-paris.fr/resources/2010-07-08-maps-database/) 0.5、[収録法の技術報告](https://perso.telecom-paristech.fr/rbadeau/assets/publication-205.pdf)、[Aix-Marseille 大学の公開配布](https://amubox.univ-amu.fr/index.php/s/iNG0xc5Td1Nv4rR)、[CC BY-NC-SA 2.0 France](https://creativecommons.org/licenses/by-nc-sa/2.0/fr/)。非営利のローカル研究に限定する。V. Emiya, R. Badeau and B. David, *Multipitch estimation of piano sounds using a new probabilistic spectral smoothness principle*, IEEE Transactions on Audio, Speech and Language Processing。引用は配布元の README の指定による。

[抽出ツール](../../research/tools/maps_notes.py) は ENSTDkCl の試験打鍵に限定する。アコースティックのアップライト Yamaha Disklavier Mark III、約50 cm の Schoeps 無指向性マイク2本。グランドの代用精度、遠距離の空間の再現、任意の録音との等価性を本資料だけで論じない。演奏と出力の対応、同音再打鍵、残響とダンパーの相互作用をストレステストする外部群。使用する音声部分は次の範囲。楽曲、製品のサンプル音源やトリルのデータを取得しない。ZIP の末尾索引でオフセットと CRC を確認し、HTTP Range を厳密に照合する。全体のダウンロードには切り替えない。

| 群 | 条件 | 組数 | 圧縮バイト範囲、末尾を含まない |
|---|---|---:|---|
| key | NO 普通の打鍵、ST 短打、RE 加速する同音打鍵 | 264、264、66 | 37883054–218657393 |
| random | RAND 機械的に抽選した2〜7鍵の同時打鍵 | 各200 | 1511532919–1809144670 |

データ展開と MIDI メタデータの確認後、波形を評価する前に分割を固定した。NO、ST、RE には鍵番号 modulo 3 が0のものを開発、1を反復検証、2を未使用の予備群とする。同じ鍵の強弱、連打中の個々の打撃を独立な楽器や試行に数えない。RAND では、昇順の鍵番号を半角カンマ区切りの十進数列にし、ASCII バイト列の SHA-256 を非負のビッグエンディアン整数として6で割った余りを用いる。0は開発、1は反復検証、その他は予備群。同じ鍵組合せを分割しない。予備群はこの解析から外す。近接マイクの同一個体を反復確認する群で、最終試験とは別。MIDI の録音時刻のずれや発音不良の可能性は配布元も明記している。長さが2.5秒に満たない短打や和音もある。ブラインド規定を満たすための無音の水増しは行わない。

~~~powershell
python research/tools/maps_notes.py key random --fetch
python research/tools/maps_notes.py key random
~~~

原音、圧縮データ、付属の打鍵制御ファイルは build-rd-ref/maps 内に保管し配布外とする。展開したファイルの SHA-256 対応表をファイル名順、インデント1、LF 終端で書いた場合、表全体の SHA-256 は key が 25799a3752df40e0d746c75bfe8e1a458871b8f539e4fea370a0bd12858e359d、random が ac75ace2eacc3ec25700b3431dfd7c7422cda2ef124bfda95d9239362f3668ee。

## 音響測定

~~~powershell
python research/tools/maps_study.py build-rd06/Release/atelier.exe dev out/rd07/mapsdev06
python research/tools/maps_study.py out/rd07/r1268.exe dev out/rd07/mapsdevr1268
python research/tests/maps_analysis.py
~~~

[解析器](../../research/tools/maps_study.py)は演奏ごとの MIDI 原本をそのまま CLI に渡す。ピッチ、時刻、打鍵強度、CC64 を別に読み、終了時刻を最後の離鍵とペダル解放の遅い方に置く。既に上がったペダルへの重複のゼロは無視する。同梱テキストには実際のキーオフよりも音の伸びが記録される場合があり、機構への入力には使わない。全波形を20 Hzで高域通過。第1打の MIDI 時刻の −100～+240 ms で、2 ms ごとのパワーが最大の0.004倍かつ初期背景（110～320 ms）の10倍を初めて超えるときに全体の時間だけを合わせる。各打撃の再整列や伸縮はしない。発音点不明、55 ms超のずれ、初期レベルが背景の18 dB上に達しないもの、有効フレームなしを記録し、全例とフラグのない例を併記する。一次集計は全例のまま。暗騒音が消えるわけではない。

- 発音後20～160 msの左右合算平均パワーを各波形の相対基準にする。発音後0～20 msと制音後30～120、150～250、320～450、600～750、860～1010 msの相対レベル差を測る。clear は実録が背景より10 dB以上強いものだけで、3桁の数は窓開始の ms。
- 100 ms のフレームを50 msずつ送り、実録が基準から−35 dB以上かつ背景より10 dB以上の場合に、相対レベル・40 ERB帯域・左右差パワーの比・2 kHz以上の比の平均絶対誤差を測る。1本の録音の多数のフレームを1件にまとめる。発音直後の高域の比は最初の100 ms。単音の field_study の初期窓とは異なる。
- RE は各打の5～50 msと、その直前40～5 msの差を取る。rise_mae は第2打以降の相対上昇量、strike_mae は第1打の基準パワーに対する各打の相対レベルの誤差。直前に残響しかない場合には記録系の暗騒音の影響が特に大きい。後半5打の平均上昇量の偏りも別に見る。同じ15打を15本の独立データにしない。

開発用は NO 90、ST 90、RE 28、RAND 194 の402件、反復検証は同じ順に87、87、20、205の399件、未使用の予備は993件。MIDI全件を確認した上で、音響ファイルの解析はこのスクリプトで dev と check のみに制限している。
