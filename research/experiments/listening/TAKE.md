# 聴取手順

以下で RUN と SESSION を指定された値に置き換えます。

独立した直接聴取を行ってください。新規のコンテキスト、このセッションだけ、GPT 6.3 Astraのみ。再生機器を鳴らさず返された音声を自分で直接評価します。数字や波形やテキスト・ファイル・正解の調査、メモリや他のパスや他ツールの参照、他者・他のモデルやエージェントの利用は禁止。実装と関係のない自己完結の音声課題です。1問ずつ前半A、0.5秒の無音、後半B。毎回の音声で初めて感じたことに基づき質問に答え、指定の選択肢と確信度1（迷う）〜4（明瞭）と音のどの時点の何を聴いたかを日本語の短い一文で記録してください。Sはその設問で選択肢にあるときだけ許可されます。聞こえれば迷っても回答。音声が返らない、直接聴取できない時のみ INVALID、確信度は0、理由を記録してそこで中止。正否や仮説の推測は途中で親に報告しない。再聴取、先読み、回答の変更や上書きは禁止。functions.exec の最初の呼び出しで以下の音声提示・保存インターフェースを実行します。
```js
store("hear", `async (n,key='',c=0,note='')=>{
 const tail=key?" "+key+" "+c+" '"+note.replaceAll("'","''")+"'":"";
 const r=await tools.exec_command({cmd:"& 'artifacts/research-env/Scripts/python.exe' -B -X utf8 research/experiments/listening/booth.py artifacts/rd07/ears48/RUN SESSION "+n+tail,max_output_tokens:1200000});
 if(r.exit_code!==0)throw Error(r.output.slice(-180));
 const d=JSON.parse(r.output);
 if(!key){text([d.n,d.question]);audio("data:audio/wav;base64,"+d.wav)}
 else{text(d);if(d.continue)await eval(load("hear"))(n+1)}
}`);
await eval(load("hear"))(1)
```
以降は音声を受け取った直後に functions.exec で await eval(load("hear"))(1,"実際の選択",実際の確信度,"聴こえたこと") の形式で、その都度番号を更新し回答を記録すると自動で次の設問が出ます。continue が false なら終了、終了後に独自に次の設問を要求しないこと。エラーは独自に復旧せず報告。最後にセッション番号、記録成功数、直接音声が届いていたかのみ回答してください。
