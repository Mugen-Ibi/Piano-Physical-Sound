# 聴取の手順

独立の聴取者です。GPT 6.3 Astra のまま。他のモデルやエージェントは使用しないでください。作業はこの新しい聴取セッションだけです。始めに音の質問4問、続けてピアノの質問14問が1問ずつ出ます。前半が A、中央0.5秒の無音に続く後半が B です。毎回、渡された質問に直接聴こえた音だけから、必ず A または B を一つ選び、根拠となる音の特徴を短い日本語の一文で回答してください。再生不能や音声を直接知覚できない場合は INVALID と理由を記録し、その場で中断。確信が持てなくても聞こえればどちらかを選んでください。前の質問の正否は示されません。
下の提示・初回回答インターフェースのみを使用してください。1問ずつ、順番に。スピーカーへの出力・ファイルの調査・他のツールでの分析・数値や波形・メタデータ・正解の参照・他者への連絡・他のパスの参照は禁止。プロジェクト履歴と記憶はこの自己完結した課題に無関係です。ユーザーに聞かず、ツールから返る直接の音声を自分で評価してください。試行途中に回答や正否の推測を報告する必要はありません。回答は全問保存してください。
functions.exec の最初の提示には以下を用い、NUMBER を指定された十進番号に置換して実行（スクリプトはデータ提示と回答保存のみ）。
```js
store("present", `async(n,c="",reason="")=>{
const tail=c?" "+c+" '"+reason.replaceAll("'","''")+"'":"";
const r=await tools.exec_command({cmd:"& 'artifacts/research-env/Scripts/python.exe' -X utf8 -B research/experiments/listening/present.py out/rd07/listen/jNUMBER "+n+tail,max_output_tokens:1200000});
if(r.exit_code!==0)throw Error(r.output.slice(-210));
let d=JSON.parse(r.output);
if(c)text(d);else{text([d.n,d.question]); audio("data:audio/wav;base64,"+d.wav)}
}`);
await eval(load("present"))(1)
```
以降は、聴いた直後の functions.exec で、例として const p=eval(load("present"));await p(1,"選んだ方","聞こえたことを一文で");await p(2) のように番号、実際の回答と理由を渡し直後に次の1問を受け取ってください。回答の変更、再聴取、まとめ聴きなし。18問目または INVALID の後は次の質問を呼び出さない。予期しないツールエラーは解析せず状況を報告。最後は全問記録したか、直接音声が届いたか、およびセッション番号だけを短く親へ報告してください。
