# F1　最初の外部検証用の凍結

2026-12-26 06:08 UTC。[B1 の予定](bivib.md)に従い、未使用の録音を解析する前に二つの Windows x64 Release 実行ファイルを選んだ。ともに既定パラメータ、CLI の 48 kHz ステレオ出力。下記の試行ではこの2本を変更しない。

| 対象 | ソース | ファイル | SHA-256 |
|---|---|---|---|
| 研究開始時 | 539016d | build-rd06/Release/atelier.exe | 08e33b301a05678997616390002ef4e559983a6e9155cfe64719ff71bb3ce067 |
| F1 | c7eb5db | out/rd07/impact17.exe | c96a12cf6a6885768b242846b3ddaf34748bee5021b173c1f0462aae5b88e2c0 |

F1 は第2期に R15、R16 の解法・加算順、R17 を加えた構成。R14 taper を追加した比較用の phase3.exe（10e7dff98e11d26951d3ad7d6ef2ea2aa771db141d4813a0747829cb584e9713）は採用しない。PCD 開発5区間の高域比誤差は 0.662 dB 減ったが、反復5区間で 0.517 dB 増えた。重心も開発で 2.64 Hz 減、反復で 3.29 Hz 増。MAPS 開発 RAND の高域比誤差も 0.339 dB 増え、現段階で演奏への一般化が弱い。

## 変更しない条件

1. B1 の信号は凍結後に初めて開く。取得途中に行ったのはアーカイブ索引、展開、ヘッダーと整合性確認だけ。展開済みの全880件の順序付きダイジェストも保存する。初回の測定は c7c257c の field_study.py と field_compare.py を元のバイト列で使う。以後の read 関数のキーワード追加は MAPS 用で、既定値は同じ5秒。事前の警報幅、窓、集計方法と対象は [B1](bivib.md) の通り。
2. [M1](maps.md) は e91c430 時点の maps_study.py による check 全399例。普通の打鍵87、短打87、同音連打20、同時打鍵205を別々に集計。全件と注意フラグを除いた結果をともに保持する。100 ms枠の相対包絡とスペクトルの平均絶対誤差、離鍵とペダル復帰の 320 ms 後、同音連打の再上昇、左右差と高域を調べる。改善の方向と大きさを報告し、合否の基準は新設しない。予備群993例の波形は開かない。
3. 2群とも初回の比較後は反復検証に移す。開発版への戻し判断や次の設計に使ってよい。最終聴取用の未使用データには数えない。[予備試聴](eartrial.md)は MAPS 開発用から選んだ基準版と同じ12事例を2セッションで逆順に提示する。結果にかかわらず F1 の選定には戻らない。

## 初回の再現

~~~powershell
New-Item -ItemType Directory build-rd-b1
python -c "import pathlib,subprocess; [pathlib.Path('build-rd-b1',s).write_bytes(subprocess.check_output(['git','show','c7c257c:research/tools/'+s])) for s in ('field_study.py','field_compare.py')]"
$env:PYTHONPATH = (Resolve-Path tools).Path
python build-rd-b1/field_study.py build-rd06/Release/atelier.exe b1 out/rd07/b1-before --workers 3
python build-rd-b1/field_study.py out/rd07/impact17.exe b1 out/rd07/b1-freeze --workers 3
python build-rd-b1/field_compare.py out/rd07/b1-before out/rd07/b1-freeze --out out/rd07/b1-change.json
python research/tools/maps_study.py build-rd06/Release/atelier.exe check out/rd07/mapscheck06 --workers 3
python research/tools/maps_study.py out/rd07/impact17.exe check out/rd07/mapscheckimpact17 --workers 3
~~~
