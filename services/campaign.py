import time, uuid, re, hashlib, json, copy
from services.dialogue_client import SCENARIOS, script, outcome

REASONS = {"yes":"explicit_confirmation","no":"explicit_negative","unclear":"ambiguous_response","silence":"response_timeout","disconnect":"disconnected_after_connection","unconnected":"connection_failed"}

def uid():
    return str(uuid.uuid4())

def init(s):
    s.setdefault("workers", [])
    s.setdefault("campaigns", [])
    s.setdefault("keys", {})
    # Upgrade only the original synthetic demo recipient. Keep call history intact.
    for w in s["workers"]:
        if w.get("name")=="Морозов" and w.get("phone")=="+700000000004" and w.get("scenario")=="unconnected":
            w["scenario"]="delayed_connection"
    if "sessions" not in s:
        s["sessions"]=[]
        s["active_session"]=None
        # Preserve existing campaigns as individual historical sessions.
        for camp in reversed(s["campaigns"]):
            session=dict(id=uid(),created=camp["created"],message=camp["message"],status="closed",campaign_ids=[camp["id"]],closed=camp["created"])
            camp["session_id"]=session["id"]
            s["sessions"].insert(0,session)
        if s["campaigns"]:
            session=s["sessions"][0]
            session["status"]="open"
            session.pop("closed",None)
            s["active_session"]=session["id"]

def ensure_session(s,message):
    session=next((x for x in s["sessions"] if x["id"]==s.get("active_session") and x["status"]=="open"),None)
    if not session:
        session=dict(id=uid(),created=time.time(),message=message,status="open",campaign_ids=[])
        s["sessions"].insert(0,session)
        s["active_session"]=session["id"]
    return session

def close_session(s):
    session=next((x for x in s["sessions"] if x["id"]==s.get("active_session") and x["status"]=="open"),None)
    if not session:
        return
    for camp in s["campaigns"]:
        if camp.get("session_id")==session["id"] and camp["status"]=="running":
            stop(s,camp["id"])
        if camp.get("session_id")==session["id"] and camp.get("resumable"):
            camp["resumable"]=False
            for call in camp["calls"]:
                if not call["result"]:
                    call.update(stage="Остановлено",result="stopped",reason="session_closed",color="gray")
    session.update(status="closed",closed=time.time())
    s["active_session"]=None

def worker(s, name, phone, scenario="yes"):
    name = name.strip()
    phone = re.sub(r"[\s()\-]", "", phone)
    if not name or len(name)>80 or not re.fullmatch(r"\+[1-9]\d{9,14}", phone):
        raise ValueError("Укажите фамилию и телефон в международном формате")
    if scenario not in SCENARIOS:
        raise ValueError("Неизвестный сценарий")
    if any(w["phone"] == phone for w in s["workers"]):
        raise ValueError("Телефон уже добавлен")
    s["workers"].append(dict(id=uid(), name=name, phone=phone, scenario=scenario))

def start(s, message, ids, key, phrase="Да, я буду", options=None):
    if not key or len(key)>128:
        raise ValueError("Требуется Idempotency-Key")
    digest = hashlib.sha256(json.dumps([message, ids, phrase, options], ensure_ascii=False).encode()).hexdigest()
    if key in s["keys"]:
        old = s["keys"][key]
        if old["digest"] != digest:
            raise ValueError("Конфликт ключа идемпотентности")
        return old["id"]
    if not message.strip() or len(message)>4000 or not ids or len(ids)!=len(set(ids)):
        raise ValueError("Нужны сообщение и получатели")
    chosen = [w.copy() for w in s["workers"] if w["id"] in ids]
    if len(chosen)!=len(ids):
        raise ValueError("Получатель не найден")
    if any(c["status"]=="running" for c in s["campaigns"]):
        raise ValueError("Кампания уже запущена")
    c = dict(id=uid(), message=message, phrase=phrase, created=time.time(), status="running", mode="simulation", calls=[])
    session=ensure_session(s,message)
    c["session_id"]=session["id"]
    session["campaign_ids"].append(c["id"])
    for i,w in enumerate(chosen):
        c["calls"].append(dict(worker=w, events=[], stage="Ожидание", color="gray", result=None,
            plan=script(message,w["scenario"],phrase,w["name"]), offset=i*17))
    s["campaigns"].insert(0,c)
    s["keys"][key] = dict(digest=digest,id=c["id"])
    return c["id"]

def tick(s, now=None):
    now = time.time() if now is None else now
    for c in s["campaigns"]:
        if c.get("mode")=="phone":
            continue
        if c.get("mode")=="voice":
            # Simulated dialing is timed independently of the browser.
            while c["status"]=="running":
                call=c["calls"][c["current_index"]]
                if not call.get("dial_due") or call["dial_due"]>now: break
                voice_no_connection(s,c["id"],call["worker"]["id"])
            if c["status"]=="running" and now-c.get("updated",c["created"])>90:
                voice_timeout(s,c["id"])
            continue
        if c["status"]!="running":
            continue
        for call in c["calls"]:
            for e in call["plan"][len(call["events"]):]:
                due = c["created"]+call["offset"]+e["at"]
                if due>now:
                    break
                event = dict(e, time=due)
                call["events"].append(event)
                call["stage"] = e["stage"]
                if e["result"] and e["result"]!="repeat":
                    call["color"],call["result"] = outcome(e["result"])
                    call["reason"] = REASONS.get(e["result"],"unknown")
            if call["stage"]=="Дозвон":
                call["color"]="active"
        if all(x["result"] for x in c["calls"]):
            c["status"]="completed"

def stop(s, cid):
    c = next((c for c in s["campaigns"] if c["id"]==cid), None)
    if not c:
        raise KeyError()
    if c["status"]=="running":
        c["status"]="stopped"
        if c.get("mode")=="phone":
            current=c["calls"][c["current_index"]]
            if current.get("dispatch")!="pending":
                c["status"]="running"
                c["stop_after_current"]=True
            for call in c["calls"]:
                if call.get("dispatch")=="pending":
                    call.update(stage="Остановлено",result="stopped",reason="operator_stopped",color="gray")
            return
        if c.get("mode")=="voice":
            index=c.get("current_index",0)
            current=c["calls"][index]
            connected=any(e["stage"].startswith("Соединение") for e in current["events"])
            if connected:
                voice_log(current,"Вызов отменён пользователем")
                current.update(stage="Вызов отменён пользователем",result="unconfirmed",reason="operator_stopped_after_connection",color="yellow")
                index+=1
            else:
                current.pop("dial_due",None)
                current.update(stage="Остановлено",color="gray")
            c["paused_index"]=index
            c["resumable"]=index<len(c["calls"])
            for x in c["calls"][index+1:]:
                if not x["result"]: x.update(stage="Ожидание",color="gray")
            return
        for x in c["calls"]:
            if not x["result"]:
                x.update(stage="Остановлено",result="stopped",reason="operator_stopped",color="yellow" if x["events"] else "gray")

def resume_voice(s,cid):
    c=next((x for x in s["campaigns"] if x["id"]==cid),None)
    if not c or c.get("mode")!="voice" or c["status"]!="stopped" or c.get("session_id")!=s.get("active_session"):
        raise ValueError("Эту серию нельзя продолжить")
    if any(x["status"]=="running" for x in s["campaigns"]):
        raise ValueError("Уже идёт другой обзвон")
    index=c.get("paused_index")
    if index is None:
        # Older stopped series marked uncalled recipients as stopped too.
        index=next((i for i,x in enumerate(c["calls"]) if not x.get("events") and x.get("result")=="stopped"),len(c["calls"]))
    if index>=len(c["calls"]): raise ValueError("Не осталось работников для дозвона")
    for call in c["calls"][index:]:
        if call.get("result")=="stopped" or not call.get("result"):
            call.update(result=None,stage="Ожидание",color="gray",events=[])
            call.pop("reason",None);call.pop("dial_due",None)
    c.update(status="running",current_index=index,resumable=False)
    begin_voice_call(c)

def public(s):
    return dict(workers=s["workers"], sessions=s.get("sessions",[]),active_session=s.get("active_session"),
        campaigns=[dict(c,calls=[{k:v for k,v in x.items() if k!="plan"} for x in c["calls"]]) for c in s["campaigns"]])




def voice_log(call,stage,speaker=None,text=None,result=None):
    call["events"].append(dict(seq=len(call["events"]),time=time.time(),stage=stage,speaker=speaker,text=text,result=result))
    call["stage"]=stage

def begin_voice_call(camp):
    call=camp["calls"][camp["current_index"]]
    call.update(stage="Набор номера",color="active",events=[])
    voice_log(call,"Набор номера · тест")
    call["dial_count"]=call.pop("starting_dial",1)
    camp["updated"]=time.time()
    camp["repeats"]=0
    camp["clarifications"]=0
    camp["attempts"]=0
    scenario=call["worker"].get("scenario")
    if scenario in ("unconnected","delayed_connection"):
        call["failed_dials"]=0
        call["dial_due"]=time.time()+2
        return
    connect_voice_call(camp,call)

def connect_voice_call(camp,call):
    from services.dialogue_client import confirmation_prompt
    voice_log(call,"Соединение · тест")
    intro="Здравствуйте! Я AI-помощник диспетчера. "
    if call.get("retry_contact"):
        intro="Здравствуйте! Я AI-помощник диспетчера. Ранее мы вам звонили, но положительного ответа не получили. Прошу ещё раз подтвердить. "
    voice_log(call,"Чтение сообщения","Диспетчер",intro+camp["message"]+" "+confirmation_prompt(camp["phrase"]))

def voice_start(s,message,ids,key,phrase="Да, я буду",dial_attempts=3,retry=False):
    if not 1<=dial_attempts<=10: raise ValueError("Число попыток должно быть от 1 до 10")
    previous={}
    for old in s["campaigns"]:
        if old.get("session_id")!=s.get("active_session"): continue
        for x in old["calls"]:
            previous.setdefault(x["worker"]["id"],x)
    cid=start(s,message,ids,key,phrase,dict(dial_attempts=dial_attempts,retry=retry))
    camp=next(c for c in s["campaigns"] if c["id"]==cid)
    if camp.get("mode")=="voice": return cid
    camp.update(mode="voice",current_index=0,seen_events={},dial_attempts=dial_attempts)
    for call in camp["calls"]:
        call.pop("plan",None)
        call.update(stage="Ожидание",color="gray",events=[])
        prior=previous.get(call["worker"]["id"])
        if retry and prior and prior.get("result")=="not_connected":
            count=prior.get("dial_count",1)
            call["starting_dial"]=count+1 if count<dial_attempts else 1
        call["retry_contact"]=bool(retry and prior and prior.get("result") in ("negative","unconfirmed") and any(e["stage"].startswith("Соединение") for e in prior["events"]))
    begin_voice_call(camp)
    return cid

def advance_voice(camp):
    camp["current_index"]+=1
    if camp["current_index"]>=len(camp["calls"]):
        camp["status"]="completed"
    else:
        begin_voice_call(camp)

def voice_event(s,cid,text,worker_id=None,event_id=None,external_dialogue=False):
    from services.dialogue_client import classify_for_worker,outcome,confirmation_prompt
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
    camp["attempts"]=camp.get("attempts",0)+1
    if label=="repeat" and camp["attempts"]<3:
        camp["repeats"]+=1
        if not external_dialogue: voice_log(call,"Повтор сообщения","Диспетчер",camp["message"]+" "+confirmation_prompt(camp["phrase"]))
    elif label=="unclear" and camp["attempts"]<3:
        from services.dialogue_client import clarification_reply
        camp["clarifications"]=camp.get("clarifications",0)+1
        if not external_dialogue: voice_log(call,"Уточнение ответа","Диспетчер",clarification_reply(text,camp["phrase"],camp["message"]))
    else:
        call["color"],call["result"]=outcome(label)
        if call.get("retry_contact") and label=="no":
            call["result"]="unconfirmed"
        call["reason"]=REASONS.get(label,"repeat_limit" if label=="repeat" else "ambiguous_response")
        if not external_dialogue and (label in ("unclear","repeat") or (call.get("retry_contact") and label=="no")):
            voice_log(call,"Подтверждение не получено","Диспетчер","Подтверждение не получено. Сообщаю об этом диспетчеру.")
        voice_log(call,"Завершено")
        advance_voice(camp)
    return camp

def voice_assistant_event(s,cid,text,worker_id,event_id):
    camp=next((x for x in s["campaigns"] if x["id"]==cid and x.get("mode")=="voice"),None)
    if not camp or not event_id or not text.strip() or len(text)>2000:
        raise ValueError("Недопустимая реплика")
    previous=camp.setdefault("seen_events",{})
    if event_id in previous:
        if previous[event_id]!=text: raise ValueError("Конфликт события")
        return camp
    call=next((x for x in camp["calls"] if x["worker"]["id"]==worker_id),None)
    if not call or not any(e["stage"].startswith("Соединение") for e in call["events"]):
        raise ValueError("Получатель не соединён")
    previous[event_id]=text
    voice_log(call,"Реплика диспетчера","Диспетчер",text)
    camp["updated"]=time.time()
    return camp

def voice_timeout(s,cid,worker_id=None):
    camp=next((x for x in s["campaigns"] if x["id"]==cid),None)
    if not camp or camp.get("mode")!="voice" or camp["status"]!="running": return
    call=camp["calls"][camp["current_index"]]
    if worker_id and call["worker"]["id"]!=worker_id: return
    voice_log(call,"Время ожидания истекло")
    call.update(color="yellow",result="unconfirmed",reason="response_timeout")
    advance_voice(camp)

def voice_cancel(s,cid,worker_id=None):
    camp=next((x for x in s["campaigns"] if x["id"]==cid),None)
    if not camp or camp.get("mode")!="voice" or camp["status"]!="running": return
    call=camp["calls"][camp["current_index"]]
    if worker_id and call["worker"]["id"]!=worker_id: return
    voice_log(call,"Вызов отменён пользователем")
    if call.get("dial_due"):
        call.pop("dial_due",None)
        call.update(color="gray",result="stopped",reason="user_cancelled_before_connection")
    else:
        call.update(color="yellow",result="unconfirmed",reason="user_cancelled_after_connection")
    advance_voice(camp)

def voice_no_connection(s,cid,worker_id=None):
    camp=next((x for x in s["campaigns"] if x["id"]==cid),None)
    if not camp or camp.get("mode")!="voice" or camp["status"]!="running": return
    call=camp["calls"][camp["current_index"]]
    if worker_id and call["worker"]["id"]!=worker_id: return
    count=call.get("dial_count",1)
    call.pop("dial_due",None)
    if call["worker"].get("scenario")=="delayed_connection" and call.get("failed_dials",0)>=2:
        connect_voice_call(camp,call)
        camp["updated"]=time.time()
        return
    call["failed_dials"]=call.get("failed_dials",0)+1
    voice_log(call,"Нет соединения · попытка "+str(count)+" из "+str(camp.get("dial_attempts",3)))
    if count>=camp.get("dial_attempts",3):
        call.update(color="red",result="not_connected",reason="connection_failed")
        voice_log(call,"Завершено")
        advance_voice(camp)
    else:
        call["dial_count"]=count+1
        call.update(stage="Повторный набор",color="active")
        voice_log(call,"Повторный набор")
        camp["updated"]=time.time()
        call["dial_due"]=time.time()+2

def retry_candidates(s,dial_attempts):
    latest={}
    for camp in s["campaigns"]:
        if camp.get("session_id")!=s.get("active_session"): continue
        for call in camp["calls"]:
            wid=call["worker"]["id"]
            latest.setdefault(wid,call)
    live={w["id"] for w in s["workers"]}
    return [wid for wid,call in latest.items() if wid in live and (
        call.get("result")=="not_connected" or
        call.get("result") in ("negative","unconfirmed"))]

def voice_retry(s,key,dial_attempts):
    ids=retry_candidates(s,dial_attempts)
    if not ids: raise ValueError("Нет работников для повторного дозвона")
    last=next(c for c in s["campaigns"] if c.get("session_id")==s.get("active_session"))
    return voice_start(s,last["message"],ids,key,last.get("phrase","Да, я буду"),dial_attempts,True)
