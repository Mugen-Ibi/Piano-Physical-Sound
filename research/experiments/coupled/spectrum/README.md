# R38 係数検査

計時解放後にのみ実行する。28792b5ffb145f3fac45e0058b59114240f156fc の engine を展開済みの隔離ツリーを REF に絶対パスで渡す。呼び出し元はこのディレクトリ、新規の build と out を用いる。MSVC x64 Release、SSE、NumPy。実時間処理や音源生成は行わない。

~~~powershell
cmake -S . -B build -A x64 "-DREF=$ref"
cmake --build build --config Release
New-Item -ItemType Directory out -ErrorAction Stop
Push-Location out
try {
    ..\build\Release\spectrum.exe
    if ($LASTEXITCODE) { throw 'dump failed' }
    python -B ..\check.py
    if ($LASTEXITCODE) { throw 'check failed' }
} finally { Pop-Location }
~~~

- dump.cpp は隔離版の strings.cpp を同じ翻訳単位に読み込み Bank と Key を直接観測する。modes.csv は末尾パディングを含む。keys.csv は既定の単精度更新に合わせた初期状態に対して soft=0,0.15,0.5,0.75,1 を与える。初期状態は各レーンに異なる二進小数を入れた検算用の合成状態。k.xh を使うので初期の打点射影のみ実コードと独立照合できる。計測は strike まで。
- results.csv は5レート×88鍵×5シフト。シフトによらない統計量は各鍵で重複する。zero は有効レーンで P=α=0 の組数。padding、存在しない副成分、w=0 は別扱い。片方だけゼロや非正質量なら該当箇所を表示して停止する。w=0 でも自由更新の検査から外さない。
- d=1 で各 gain は二乗ノルム比の最大値から1を引く。L は共通損失単体、normal は回転半径を含めた T、D は質量直交化した速度損失半段、lateral と secondary は独立。_n は最悪部分音。_above は二重精度の固有値計算の丸めと区別するため 1+1e−13 超の部分音数。小さい正値も gain に残し、境界例は高精度再確認が必要。全て |d|≤1 の条件付き。半段 D の零入力時にも同じ計量を使う。状態演算の浮動小数点誤差は証明対象外。
- radius_error は保存半径と、同じ単精度の損失率と dt から倍精度で再計算した半径の最大絶対差。radius_gain と ideal_gain のみ半径そのものから1を引く。rounded_above は理想半径≤1 で実半径>1 の数。角度や係数生成の全誤差を代表しない。
- reciprocal は M B=p の相対差、reciprocal_f32 は単位力の wα 積だけを単精度に丸めた場合。y_scaled は k.xh との差を各項絶対値和で規格化。CsA は保存係数の (I−A)B、CsB は厳密回転の定荷重応答から得た弦単独の m/N。excess_ratio は CsA/CsB−1。offwire は p=0 の有効成分に生じる A 案の単位荷重応答 x の絶対値和。実装の圧縮更新や損失後の射影、荷重依存の丸めは別試験とする。

## 再現時の補足

実測版は Windows x64、MSVC 19.52.37032、CMake 4.5.2、Python 3.13.14、NumPy 2.4.6、mpmath 1.3.0。リポジトリ内に置いた本資料のディレクトリを起点に、上のコマンドの前に次を実行する。再現時は新規ディレクトリにソース4点をコピーし、$top をリポジトリ絶対パスに置き換えてよい。

~~~powershell
$env:OPENBLAS_NUM_THREADS=1
$env:MKL_NUM_THREADS=1
$top=git rev-parse --show-toplevel
$ref=(New-Item -ItemType Directory ref -ErrorAction Stop).FullName
git -C $top archive --format=tar -o "$ref/source.tar" 28792b5ffb145f3fac45e0058b59114240f156fc engine
tar -xf "$ref/source.tar" -C $ref
~~~

ビルドに --parallel 2 を付けた。上の手順に続けて out に移動し、次を実行する。Python の assert を有効にしておく。

~~~powershell
python -B ..\verify.py | Tee-Object verify.txt
if ($LASTEXITCODE) { throw 'verify failed' }
~~~

[結果と判定](review.md)、[ハッシュ](sha256.txt)。実行ファイルはビルドパスなどに依存し得る。repeat は別ディレクトリで同じバイナリと check.py を再実行した照合用データ。
