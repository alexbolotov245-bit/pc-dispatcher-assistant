from pathlib import Path
p=Path('services/campaign.py')
s=p.read_text(encoding='utf-8-sig')
s=s[:s.index('def voice_start(')]
s+='''
def voice_log(call,stage,speaker=None,text=None,result=None):
    call["events"].append(dict(seq=len(call["events"]),time=time.time(),stage=stage,speaker=speaker,text=text,result=result))
    call["stage"]=stage

def begin_voice_call(camp):
    from services.dialogue import confirmation_prompt
    call=camp["calls"][camp["current_index"]]
    call.update(stage="Набор номера",color="active",events=[])
    voice_log(call,"Набор номера · тест")
    voice_log(call,"Соединение · тест")
    voice_log(call,"Чтение сообщения","Диспетчер","Здравствуйте! Я AI-помощник диспетчера. "+camp["message"]+" "+confirmation_prompt(camp["phrase"]))
    camp["updated"]=time.time()
    camp["repeats"]=0

def voice_start(s,message,ids,key,phrase="Да, я буду"):
    cid=start(s,message,ids,key,phrase)
    camp=next(c for c in s["campaigns"] if c["id"]==cid)
    if camp.get("mode")=="voice": return cid
    camp.update(mode="voice",current_index=0,seen_events={})
    for call in camp["calls"]:
        call.pop("plan",None)
        call.update(stage="Ожидание",color="gray",events=[])
    begin_voice_call(camp)
    return cid

def advance_voice(camp):
    camp["current_index"]+=1
    if camp["current_index"]>=len(camp["calls"]):
        camp["status"]="completed"
    else:
        begin_voice_call(camp)

def voice_event(s,cid,text,worker_id=None,event_id=None):
    from services.dialogue import classify_for_worker,outcome,confirmation_prompt
    camp=next((x for x in s["campaigns"] if x["id"]==cid),None)
    if not camp or camp.get("mode")!="voice":
        raise ValueError("Голосовой тест не найден")
    if event_id and event_id in camp["seen_events"]:
        if camp["seen_events"][event_id]!=text: raise ValueError("Конфликт события")
        return camp
    if camp["status"]!="running": raise ValueError("Голосовой тест завершён")
    call=camp["calls"][camp["current_index"]]
    if worker_id and call["worker"]["id"]!=worker_id: raise ValueError("Получатель изменился")
    if not text.strip() or len(text)>2000: raise ValueError("Введите ответ")
    if event_id: camp["seen_events"][event_id]=text
    label=classify_for_worker(text,call["worker"]["name"],camp["phrase"])
    voice_log(call,"Получен ответ","Работник",text,label)
    camp["updated"]=time.time()
    if label=="repeat" and camp["repeats"]<1:
        camp["repeats"]+=1
        voice_log(call,"Повтор сообщения","Диспетчер",camp["message"]+" "+confirmation_prompt(camp["phrase"]))
    else:
        call["color"],call["result"]=outcome(label)
        call["reason"]=REASONS.get(label,"repeat_limit" if label=="repeat" else "ambiguous_response")
        voice_log(call,"Завершено")
        advance_voice(camp)
    return camp

def voice_timeout(s,cid,worker_id=None):
    camp=next((x for x in s["campaigns"] if x["id"]==cid),None)
    if not camp or camp.get("mode")!="voice" or camp["status"]!="running": return
    call=camp["calls"][camp["current_index"]]
    if worker_id and call["worker"]["id"]!=worker_id: return
    voice_log(call,"Время ожидания истекло")
    call.update(color="yellow",result="unconfirmed",reason="response_timeout")
    advance_voice(camp)
'''
p.write_text(s,encoding='utf8')
p=Path('app.py');s=p.read_text(encoding='utf-8-sig')
s=s.replace('    phrase: str = Field(default="Да, я буду", min_length=3, max_length=80)','    phrase: str = Field(default="Да, я буду", min_length=3, max_length=80)\n    worker_id: str | None = None\n    event_id: str | None = None')
s=s.replace('c.voice_event(s,b["id"],b["message"])','c.voice_event(s,b["id"],b["message"],b.get("worker_id"),b.get("event_id"))')
s=s.replace('c.voice_timeout(s,b["id"])','c.voice_timeout(s,b["id"],b.get("worker_id"))')
p.write_text(s,encoding='utf8')

