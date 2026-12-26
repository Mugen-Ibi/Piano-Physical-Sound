
# M1　実機のスタッカート、連打、和音の検証

## 対象と分割

[Emiya・Badeau・David の MAPS](https://adasp.telecom-paris.fr/resources/2010-07-08-maps-database/) 0.5、[収録法の技術報告](https://perso.telecom-paristech.fr/rbadeau/assets/publication-205.pdf)、[Aix-Marseille 大学の公開配布](https://amubox.univ-amu.fr/index.php/s/iNG0xc5Td1Nv4rR)、[CC BY-NC-SA 2.0 France](https://creativecommons.org/licenses/by-nc-sa/2.0/fr/)。非営利のローカル研究に限定する。V. Emiya, R. Badeau and B. David, *Multipitch estimation of piano sounds using a new probabilistic spectral smoothness principle*, IEEE Transactions on Audio, Speech and Language Processing。引用は配布元の README の指定による。

[抽出ツール](../../tools/maps_notes.py) は ENSTDkCl の試験打鍵に限定する。アコースティックのアップライト Yamaha Disklavier Mark III、約50 cm の Schoeps 無指向性マイク2本。グランドの代用精度、遠距離の空間の再現、任意の録音との等価性を本資料だけで論じない。演奏と出力の対応、同音再打鍵、残響とダンパーの相互作用をストレステストする外部群。使用する音声部分は次の範囲。楽曲、製品のサンプル音源やトリルのデータを取得しない。ZIP の末尾索引でオフセットと CRC を確認し、HTTP Range を厳密に照合する。全体のダウンロードには切り替えない。

| 群 | 条件 | 組数 | 圧縮バイト範囲、末尾を含まない |
|---|---|---:|---|
| key | NO 普通の打鍵、ST 短打、RE 加速する同音打鍵 | 264、264、66 | 37883054–218657393 |
| random | RAND 機械的に抽選した2〜7鍵の同時打鍵 | 各200 | 1511532919–1809144670 |

データ展開と MIDI メタデータの確認後、波形を評価する前に分割を固定した。NO、ST、RE には鍵番号 modulo 3 が0のものを開発、1を反復検証、2を未使用の予備群とする。同じ鍵の強弱、連打中の個々の打撃を独立な楽器や試行に数えない。RAND では、昇順の鍵番号を半角カンマ区切りの十進数列にし、ASCII バイト列の SHA-256 を非負のビッグエンディアン整数として6で割った余りを用いる。0は開発、1は反復検証、その他は予備群。同じ鍵組合せを分割しない。予備群はこの解析から外す。近接マイクの同一個体を反復確認する群で、最終試験とは別。MIDI の録音時刻のずれや発音不良の可能性は配布元も明記している。長さが2.5秒に満たない短打や和音もある。ブラインド規定を満たすための無音の水増しは行わない。

~~~powershell
python tools/maps_notes.py key random --fetch
python tools/maps_notes.py key random
~~~

原音、圧縮データ、付属の打鍵制御ファイルは build-rd-ref/maps 内に保管し配布外とする。展開したファイルの SHA-256 対応表をファイル名順、インデント1、LF 終端で書いた場合、表全体の SHA-256 は key が 25799a3752df40e0d746c75bfe8e1a458871b8f539e4fea370a0bd12858e359d、random が ac75ace2eacc3ec25700b3431dfd7c7422cda2ef124bfda95d9239362f3668ee。
