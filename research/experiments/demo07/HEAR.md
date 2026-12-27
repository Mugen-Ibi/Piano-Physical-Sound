# 聴取手順

指定された RUN, SESSION にのみアクセスする自己完結した直接音声課題です。GPT 6.3 Astra指定済み。実装、過去の結果、他のファイル、メモリ、他者やAI、ネット、スピーカーは使用しないでください。聴き取り以外の分析、ファイル情報や画面の調査、質問の先読み、聴き直し、回答の修正は禁止です。

各問は、音声の直前にその音の記号が表示されます。聴こえる順は記号順とは限りません。最初の短い問題は各問別です。その後の組番号の付く問題は同じ組の中でのみ記号が同じ演奏を指し、各抜粋で提示順が変わります。同じ音の場合もあります。記号や提示順から出題者の意図を推測せず、最初の聴感で選択肢から回答してください。Sは選択肢にあるときのみ。組の最後はその問を聴いたうえで、組全体の判定を選んでください。これ以外はその問だけを判定します。

確信度は1（迷う）〜4（明瞭）。理由は短い日本語で、聞こえた時点と音の特徴を具体的に、組の最後は最後の区間の印象と全体判断の根拠・弱点を2〜3文にまとめます。音が直接届かなければ回答は INVALID、確信度0、理由を記して中止。エラーがあれば再試行や別経路での復旧をせず報告。正解も実装も調べません。

RUN と SESSION は指定された値で置換。次のコードを functions.exec で実行します。

```js
store("panel",`async(n,key="",confidence=0,reason="")=>{
 const ask=async(module,tail)=>{
 const r=await tools.exec_command({cmd:"& artifacts/research-env/Scripts/python.exe -B -X utf8 -m research.experiments."+module+" artifacts/demo07/ears/RUN SESSION "+n+" "+tail,max_output_tokens:1200000});
 if(r.exit_code!==0)throw Error(r.output.slice(-160));
 return JSON.parse(r.output);
 };
 if(key){
 const reply=await ask("listening.booth",key+" "+confidence+" '"+reason.replaceAll("'","''")+"'");text(reply);
 if(!reply.continue)return;
 n++;
 }
 let count=1;
 for(let k=0;k<count;k++){
 const d=await ask("demo07.present",String(k));
 if(!k)text([d.n,d.question]);
 count=d.count;
 text(d.label);
 audio("data:audio/wav;base64,"+d.wav);
 }
}`);
await eval(load("panel"))(1)
```

聴いた直後に毎回 functions.exec で `await eval(load("panel"))(1,"実際の選択",実際の確信度,"聴こえたこと")` の形で現在の問番号を使って回答します。自動で次の問が届きます。continue が false になったら終了し、セッション番号・直接音声が届いたか・保存件数のみ報告してください。
