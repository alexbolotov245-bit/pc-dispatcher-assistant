import pytest
from services import campaign as c
from services.dialogue import classify_for_worker

@pytest.mark.parametrize("text,expected",[
 ("Соколов. Да, я вышел.","yes"),
 ("Да, я вышел, Соколов","yes"),
 ("Да, я вышел","unclear"),
 ("Кузнецов. Да, я вышел","unclear"),
 ("Соколов, нет, я не вышел","unclear"),
 ("Нет","no"),
 ("Прошу повторить","repeat"),
])
def test_confirmation(text,expected):
 assert classify_for_worker(text,"Соколов","Да, я вышел")==expected

def test_voice_lifecycle():
 s={};c.init(s);c.worker(s,"Соколов","+70000000001")
 cid=c.voice_start(s,"Вы вышли на смену?",[s["workers"][0]["id"]],"key","Да, я вышел")
 c.voice_event(s,cid,"Прошу повторить")
 c.voice_event(s,cid,"Соколов. Да, я вышел.")
 camp=s["campaigns"][0];call=camp["calls"][0]
 assert camp["status"]=="completed" and call["result"]=="confirmed"
 assert call["events"][-2]["text"]=="Соколов. Да, я вышел."
 assert len(call["events"])>=4

def test_voice_timeout():
 s={};c.init(s);c.worker(s,"Соколов","+70000000001")
 cid=c.voice_start(s,"Вы будете?",[s["workers"][0]["id"]],"key")
 c.tick(s,s["campaigns"][0]["created"]+100)
 assert s["campaigns"][0]["calls"][0]["result"]=="unconfirmed"


def test_sequential_voice_answers_are_isolated():
 s={};c.init(s)
 c.worker(s,"Соколов","+70000000001")
 c.worker(s,"Кузнецов","+70000000002")
 ids=[w["id"] for w in s["workers"]]
 cid=c.voice_start(s,"Вы вышли на смену?",ids,"multi","Да, я вышел")
 camp=s["campaigns"][0]
 c.voice_event(s,cid,"Соколов. Да, я вышел.",ids[0],"e1")
 assert camp["current_index"]==1
 assert camp["calls"][0]["result"]=="confirmed"
 assert camp["calls"][1]["result"] is None
 assert all(e.get("speaker")!="Работник" for e in camp["calls"][1]["events"])
 c.voice_event(s,cid,"Соколов. Да, я вышел.",ids[0],"e1")
 with pytest.raises(ValueError):c.voice_event(s,cid,"Нет",ids[0],"e2")
 c.voice_event(s,cid,"Нет",ids[1],"e3")
 assert camp["status"]=="completed"
 assert camp["calls"][1]["result"]=="negative"
 assert [e["text"] for e in camp["calls"][1]["events"] if e.get("speaker")=="Работник"]==["Нет"]

def test_question_keeps_dialogue_open_until_confirmation():
 s={};c.init(s)
 c.worker(s,"Соколов","+70000000001")
 cid=c.voice_start(s,"Подойдите в диспетчерскую",[s["workers"][0]["id"]],"question")
 camp=s["campaigns"][0]
 c.voice_event(s,cid,"Что случилось?")
 call=camp["calls"][0]
 assert camp["status"]=="running" and call["result"] is None
 assert call["events"][-1]["speaker"]=="Диспетчер"
 assert "руководителя" in call["events"][-1]["text"]
 c.voice_event(s,cid,"Соколов. Да, я буду.")
 assert camp["status"]=="completed" and call["result"]=="confirmed"

def test_purpose_question_uses_message_context():
 s={};c.init(s);c.worker(s,"Кузнецов","+70000000001")
 cid=c.voice_start(s,"Сегодня плановый инструктаж.",[s["workers"][0]["id"]],"purpose")
 c.voice_event(s,cid,"Для чего диспетчер собирает?")
 call=s["campaigns"][0]["calls"][0]
 assert call["result"] is None
 assert "инструктаж" in call["events"][-1]["text"]
 c.voice_event(s,cid,"Кузнецов, да, я буду")
 assert call["result"]=="confirmed"

def test_clarification_limit_and_next_worker():
 s={};c.init(s)
 c.worker(s,"Соколов","+70000000001");c.worker(s,"Орлов","+70000000002")
 cid=c.voice_start(s,"Инструктаж",[w["id"] for w in s["workers"]],"limit")
 camp=s["campaigns"][0]
 for _ in range(2):c.voice_event(s,cid,"Не знаю")
 assert camp["current_index"]==0 and camp["calls"][0]["result"] is None
 c.voice_event(s,cid,"Не знаю")
 assert camp["current_index"]==1 and camp["calls"][0]["result"]=="unconfirmed"
 assert any("Сообщаю" in (e.get("text") or "") for e in camp["calls"][0]["events"])
 c.voice_event(s,cid,"Нет")
 assert camp["status"]=="completed"

def test_cancel_one_call_keeps_campaign_running():
 s={};c.init(s)
 c.worker(s,"Соколов","+70000000001");c.worker(s,"Орлов","+70000000002")
 ids=[w["id"] for w in s["workers"]]
 cid=c.voice_start(s,"Инструктаж",ids,"cancel")
 c.voice_cancel(s,cid,ids[0])
 camp=s["campaigns"][0]
 assert camp["calls"][0]["color"]=="yellow"
 assert camp["calls"][0]["reason"]=="user_cancelled_after_connection"
 assert camp["current_index"]==1
 c.voice_cancel(s,cid,ids[0])
 assert camp["current_index"]==1
 c.voice_event(s,cid,"Орлов, я не буду",ids[1])
 assert camp["calls"][1]["result"]=="negative"

def test_external_voice_dialogue_and_late_assistant_line_stay_with_worker():
 s={};c.init(s)
 c.worker(s,"Соколов","+70000000001");c.worker(s,"Орлов","+70000000002")
 ids=[w["id"] for w in s["workers"]]
 cid=c.voice_start(s,"Инструктаж",ids,"external")
 camp=s["campaigns"][0]
 c.voice_event(s,cid,"Что случилось?",ids[0],"worker-1",True)
 first=camp["calls"][0]
 assert camp["current_index"]==0
 assert first["events"][-1]["speaker"]=="Работник"
 c.voice_assistant_event(s,cid,"Подробности сообщит руководитель. Подтвердите участие.",ids[0],"assistant-1")
 c.voice_event(s,cid,"Соколов, да, я буду",ids[0],"worker-2",True)
 assert camp["current_index"]==1 and first["result"]=="confirmed"
 c.voice_assistant_event(s,cid,"Спасибо, Соколов.",ids[0],"assistant-2")
 c.voice_assistant_event(s,cid,"Спасибо, Соколов.",ids[0],"assistant-2")
 assert sum(e.get("text")=="Спасибо, Соколов." for e in first["events"])==1
 assert all(e.get("text")!="Спасибо, Соколов." for e in camp["calls"][1]["events"])
 with pytest.raises(ValueError):c.voice_event(s,cid,"Соколов, да, я буду",ids[0],"worker-3",True)

