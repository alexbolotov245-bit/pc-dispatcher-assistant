from pathlib import Path
def edit(p,f):
 p=Path(p);s=p.read_text(encoding='utf-8-sig');p.write_text(f(s),encoding='utf8')
def app(s):
 s=s.replace('"voice_start","voice_event"]','"voice_start","voice_event","voice_timeout"]')
 s=s.replace('            elif op=="stop":','            elif op=="voice_timeout":\n                c.voice_timeout(s,b["id"])\n            elif op=="stop":')
 s+='\n@app.get("/voice.js")\ndef voice_js():\n    return FileResponse(ROOT/"public"/"voice.js",media_type="text/javascript")\n'
 return s
edit('app.py',app)
def camp(s):
 return s+'''
def voice_timeout(s,cid):
    camp=next((x for x in s["campaigns"] if x["id"]==cid),None)
    if not camp or camp.get("mode")!="voice" or camp["status"]!="running": return
    call=camp["calls"][0]
    voice_log(call,"Время ожидания истекло")
    call.update(color="yellow",result="unconfirmed",reason="response_timeout")
    camp["status"]="completed"
'''
edit('services/campaign.py',camp)
def demo(s):
 s=s.replace('const promptText="Подтвердите, что вы поняли поставленную задачу. Как вы её поняли? Ответьте: да, нет или прошу повторить";','const promptText="Для подтверждения назовите свою фамилию и скажите: ";')
 s=s.replace('const now=Date.now()/1000;','const now=Date.now()/1000;')
 s=s.replace('for(const c of ds.campaigns){if(c.status!=="running")continue;','''for(const c of ds.campaigns){if(c.status!=="running")continue;
 if(c.mode==="voice"){if(now-c.updated>90)demoVoiceTimeout(c);continue;}''')
 s=s.replace('c.message+" "+promptText','c.message+" "+promptText+(c.phrase||"Да, я буду")+"."')
 s=s.replace('[11,"Подтверждение","Работник","Да","confirmed"]','[11,"Подтверждение","Работник",x.worker.name+". "+(c.phrase||"Да, я буду")+".","confirmed"]')
 s=s.replace('yes:"Да",no:','yes:x.worker.name+". "+(c.phrase||"Да, я буду")+".",no:')
 s=s.replace('message:b.message,created:','message:b.message,phrase:b.phrase||"Да, я буду",created:')
 s=s.replace('}else if(b.op==="stop"){','''}else if(b.op==="voice_start"){
   let w=ds.workers.find(w=>w.id===b.ids[0]);
   if(!w||b.ids.length!==1||!b.message.trim()||ds.campaigns.some(c=>c.status==="running"))fail();
   let now=Date.now()/1000, phrase=b.phrase||"Да, я буду";
   ds.campaigns.unshift({id:id(),message:b.message,phrase,created:now,updated:now,status:"running",mode:"voice",repeats:0,
    calls:[{worker:{...w},color:"active",stage:"Чтение сообщения",result:null,offset:0,events:[{time:now,stage:"Чтение сообщения",speaker:"Диспетчер",text:"Здравствуйте! Я AI-помощник диспетчера. "+b.message+" "+promptFor(phrase)}]}]});
  }else if(b.op==="voice_event"){
   let c=ds.campaigns.find(c=>c.id===b.id&&c.mode==="voice"&&c.status==="running");if(!c)fail();
   let x=c.calls[0], label=classifyVoice(b.message,x.worker.name,c.phrase), now=Date.now()/1000;
   x.events.push({time:now,stage:"Получен ответ",speaker:"Работник",text:b.message,result:label});x.stage="Получен ответ";c.updated=now;
   if(label==="repeat"&&c.repeats<1){c.repeats++;x.events.push({time:now,stage:"Повтор сообщения",speaker:"Диспетчер",text:c.message+" "+promptFor(c.phrase)})}
   else{x.color=label==="yes"?"green":"yellow";x.result=label==="yes"?"confirmed":label==="no"?"negative":"unconfirmed";x.stage="Завершено";c.status="completed"}
  }else if(b.op==="voice_timeout"){
   let c=ds.campaigns.find(c=>c.id===b.id&&c.mode==="voice"&&c.status==="running");if(c)demoVoiceTimeout(c);
  }else if(b.op==="stop"){''')
 s+='''\nfunction demoVoiceTimeout(c){c.status="completed";let x=c.calls[0];x.result="unconfirmed";x.color="yellow";x.stage="Время ожидания истекло";x.events.push({time:Date.now()/1000,stage:x.stage})}\n'''
 return s
edit('public/demo.js',demo)

