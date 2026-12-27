from services import campaign as c


def test_manual_retry_keeps_unconfirmed_and_excludes_confirmed():
    s = {}
    c.init(s)
    c.worker(s, "Соколов", "+70000000001")
    c.worker(s, "Орлов", "+70000000002")
    ids = [w["id"] for w in s["workers"]]
    cid = c.voice_start(s, "Инструктаж", ids, "initial")
    c.voice_event(s, cid, "Соколов. Да, я буду.", ids[0])
    c.voice_event(s, cid, "Нет", ids[1])
    assert c.retry_candidates(s, 3) == [ids[1]]
    retry = c.voice_retry(s, "retry", 3)
    call = s["campaigns"][0]["calls"][0]
    assert call["retry_contact"] and "Ранее" in call["events"][-1]["text"]
    c.voice_event(s, retry, "Нет", ids[1])
    assert call["result"] == "unconfirmed" and call["color"] == "yellow"
    assert c.retry_candidates(s, 3) == [ids[1]]


def test_retry_includes_both_unconfirmed_and_unreachable():
    s = {}
    c.init(s)
    c.worker(s, "Орлов", "+70000000003", "no")
    c.worker(s, "Морозов", "+70000000004", "delayed_connection")
    ids = [w["id"] for w in s["workers"]]
    cid = c.voice_start(s, "Инструктаж", ids, "initial")
    c.voice_event(s, cid, "Нет", ids[0])
    for _ in range(3):
        c.voice_no_connection(s, cid, ids[1])
    call = s["campaigns"][0]["calls"][1]
    assert any(e["stage"].startswith("Соединение") for e in call["events"])
    assert call["dial_count"] == 3 and call["result"] is None
    c.voice_event(s, cid, "Морозов. Да, я буду.", ids[1])
    assert c.retry_candidates(s, 3) == [ids[0]]


def test_delayed_connection_respects_dial_limit():
    s = {}
    c.init(s)
    c.worker(s, "Морозов", "+70000000004", "delayed_connection")
    wid = s["workers"][0]["id"]
    cid = c.voice_start(s, "Инструктаж", [wid], "limited", dial_attempts=2)
    for _ in range(2):
        c.voice_no_connection(s, cid, wid)
    call = s["campaigns"][0]["calls"][0]
    assert call["result"] == "not_connected" and call["color"] == "red"


def test_unconnected_uses_dial_budget():
    s = {}
    c.init(s)
    c.worker(s, "Морозов", "+70000000003", "unconnected")
    wid = s["workers"][0]["id"]
    cid = c.voice_start(s, "Инструктаж", [wid], "dial", dial_attempts=3)
    call = s["campaigns"][0]["calls"][0]
    assert call["dial_due"] and not any(e["stage"].startswith("Соединение") for e in call["events"])
    for _ in range(3):
        c.voice_no_connection(s, cid, wid)
    assert call["result"] == "not_connected" and call["dial_count"] == 3
    assert c.retry_candidates(s, 3) == [wid]
    assert c.retry_candidates(s, 4) == [wid]
    retry = c.voice_retry(s, "more", 4)
    c.voice_no_connection(s, retry, wid)
    assert s["campaigns"][0]["calls"][0]["dial_count"] == 4
    assert c.retry_candidates(s, 4) == [wid]
