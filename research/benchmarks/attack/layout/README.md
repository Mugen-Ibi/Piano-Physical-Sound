# R39t　SSE2 と AVX2 のリンク配置対照

**製品への統合は保留。** 3433956（A）と 9508a84（B）の SSE2 を単独搭載したまま、AVX2 の render 全18関数の位置・命令列・直接参照先を固定できた。単純な順序指定で揃うのは関数位置まで。参照先も揃えるための埋め草の量は出力依存で、製品に固定値を入れる根拠はない。計時は実施していない。以前の超過警報の判定は変えない。

## 再現

Windows x64、MSVC 14.52.37025。リポジトリ直下で、当時の capacity ビルド r39base と r39q（tree、bin、source.tar、build.json を含む）が必要。[ビルド](build.py) は CMakeCache の link.exe に対応する VC 環境を使う。[照合](audit.py) は静的解析と無計時の合成入力試験のみ。下の名前は毎回新規の英数字とする。今回の保存先は artifacts/rd07/layout39/final。生成済み PE を加工しない。

~~~powershell
$py = 'artifacts/research-env/Scripts/python.exe'
& $py -B research/benchmarks/attack/layout/build.py replicate1
if ($LASTEXITCODE) { throw 'build' }
& $py -B research/benchmarks/attack/layout/audit.py replicate1
~~~

[今回の識別情報と実測値](evidence.json)には元のオブジェクト、各リンク出力の SHA-256 を含めた。リンク時刻などで再生成ファイルのハッシュは変わり得る。既存 COFF の来歴は元のビルドに依存する。元の両ライブラリに同じ A の probe をリンクし直し、各回の計測用 PE と .text の全長一致を要求した。他の構成は A の probe・共通処理・wide 2点を共有する。直接リンク順は piano、cpu、radiation、plate、wide strings、passive、core strings。後者だけを各版から取る。CLI と DLL は A のアプリ・API ソースとこの順のエンジンで別途リンクした確認用出力。配布バイナリそのものは未検証。

## 結果

RVA はイメージ先頭からの位置。元の wide の COFF を使い、相対再配置部分を除いて関数全長が PE に一意に見つかることを確認した後、再配置後の全バイトと参照先を比較した。参照は同じ先への重複を含む。固定数は全体で関数18、参照455。

|構成|固定 RVA|同一命令列|固定参照先|
|---|---:|---:|---:|
|元のライブラリ（archive）|0|0|0|
|直接リンク（order・cli・dll）|18|0|54|
|A の末尾に 64,128 B（pad）|18|18|455|
|同量を CLI・DLL に適用（padcli・paddll）|18|0|437|
|CLI・DLL で 64,144 B（adjustedcli・adjusteddll）|18|18|455|
|両版同時搭載（pair）|18|18|455|

[埋め草](pad.asm) は MSVC の .text$mn に未呼出しの 0xCC を置く。計測用 EXE の .text 差は 64,144 B。追加オブジェクトによる整列の影響を含む実際の差をリンク後に確認して長さを決めた。計時結果を使った調整はない。直接リンクだけでは383参照が EXE で +65,536 B、CLI・DLL で +61,440 B 動き、別の18参照が +64,144 B 動く。後者にはスタック保護の __security_check_cookie がある。最終的に全455箇所で参照先の先頭32 B も照合した。計測用 EXE のファイルサイズは A が 724,992 → 789,504 B、B は 791,040 B。

マップ上で Piano::render、Model::block、Receivers::block、makeAVX、receiveAVX、先行する Bank::block・strike の位置も対内で一致した。Bank は同名関数の先頭を使うため、順序を変えた構成にこの判定を流用できない。固定できた範囲は限定的で、特に共通処理からの参照、例外情報、間接呼出先を含む経路全体の同一性は保証しない。ASLR 下の絶対番地やキャッシュ挙動は測っていない。

## 対照としての使い方

- pad は .text の先頭から receiveAVX 手前までに17バイトの差が残る。最初の wide render からは RVA 216,619 手前まで連続一致。order では同じ先頭区間で3,477バイトが異なった。order の A と pad の A を比べれば SSE2 の式と AVX2 の入口位置を維持したまま参照の移動などの影響を調べられる。B は同じ入力で再リンクしたもの。元の実験との間にも順序変更があるため、元の警報の原因をこの対だけで断定できない。
- [同時搭載](select.cpp) は SSE2 の factory をコンパイル時に別名にして、生成時だけ volatile 1バイトで選ぶ。.text 全498,760 B が一致し、デバッグディレクトリの時刻を除いた .rdata も一致。.data の相違は先頭1バイトだけ。AVX2 側は自己対照に相当する。実行物は両側793,088 B。二重の実装を保守する理由は製品にはない。
- [出力確認](signal.cpp) は独立した専用 EXE で archive・order・pad・pair 各2本。96 kHz、64フレーム、全鍵再打鍵とペダル変更を含む合成入力。各幅64,000ステレオフレームの float 出力は同幅内で全8本がビット一致。これは PCM をメモリで照合した限定試験。計測用 EXE、CLI、DLL の実行検証、全鍵個別の回帰試験、聴取は含まない。
- 製品で検討する余地があるのは、共通部と wide を先に並べた OBJECT ターゲットを最終リンクに直接渡す案。CMake で表現できても、静的アーカイブ経由や利用側のリンク順、LTO、コンパイラ変更後に同じ位置は保証されない。SDK 消費者のリンク位置までは制御できない。MASM、COFF 節名、容量合わせは Windows の研究用に限定し、GNU 系や別バージョンでは改めて最終成果物を調べる。個別ビルドごとの埋め草再計算と約64 KBの増加を恒常的に負担する根拠は得られていない。
