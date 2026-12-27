import time
import pytest
from services import campaign as c
from services.dialogue import classify, script

@pytest.mark.parametrize("text,label",[("Да!","yes"),("Нет","no"),("Прошу повторить","repeat"),("Может быть","unclear"),("Да нет","unclear")])
def test_classification(text,label):
    assert classify(text)==label

@pytest.mark.parametrize("scenario,result",[("yes","confirmed"),("no","negative"),("repeat","confirmed"),("unclear","unconfirmed"),("silence","unconfirmed"),("unconnected","not_connected"),("disconnect","unconfirmed")])
def test_outcomes(scenario,result):
    s={};c.init(s);c.worker(s,"Тест","+70000000001",scenario)
    cid=c.start(s,"Тестовое сообщение",[s["workers"][0]["id"]],"key")
    camp=s["campaigns"][0]
    c.tick(s,camp["created"]+100)
    assert camp["calls"][0]["result"]==result
    assert camp["status"]=="completed"
    before=len(camp["calls"][0]["events"])
    c.tick(s,camp["created"]+200)
    assert len(camp["calls"][0]["events"])==before
    assert c.start(s,"Тестовое сообщение",[s["workers"][0]["id"]],"key")==cid

def test_snapshot_stop_and_conflict():
    s={};c.init(s);c.worker(s,"Тест","+70000000001")
    ids=[s["workers"][0]["id"]];cid=c.start(s,"Первое",ids,"a")
    s["workers"][0]["name"]="Изменено"
    assert s["campaigns"][0]["calls"][0]["worker"]["name"]=="Тест"
    with pytest.raises(ValueError):c.start(s,"Другое",ids,"a")
    c.stop(s,cid);c.tick(s,time.time()+1000)
    assert s["campaigns"][0]["status"]=="stopped"

def test_validation():
    s={};c.init(s)
    with pytest.raises(ValueError):c.worker(s,"Тест","123")
    c.worker(s,"Тест","+70000000001")
    with pytest.raises(ValueError):c.worker(s,"Другой","+70000000001")

