from services import campaign as c


def test_close_session_preserves_attempts_and_starts_separate_history():
    s = {}
    c.init(s)
    c.worker(s, "Соколов", "+70000000001")
    c.worker(s, "Орлов", "+70000000002")
    ids = [w["id"] for w in s["workers"]]
    first = c.voice_start(s, "Вы на смене?", ids, "first")
    c.voice_event(s, first, "Соколов. Да, я буду.", ids[0])
    c.voice_event(s, first, "Нет", ids[1])
    retry = c.voice_start(s, "Вы на смене?", [ids[1]], "retry")
    c.voice_event(s, retry, "Орлов. Да, я буду.", ids[1])
    session_id = s["active_session"]
    c.close_session(s)
    assert s["active_session"] is None
    session = s["sessions"][0]
    assert session["status"] == "closed" and session["campaign_ids"] == [first, retry]
    new = c.voice_start(s, "Вы будете на инструктаже?", [ids[0]], "new")
    assert s["active_session"] != session_id
    assert s["campaigns"][0]["id"] == new
    assert s["campaigns"][-1]["calls"][0]["result"] == "confirmed"


def test_close_stops_running_calls_without_confirming():
    s = {}
    c.init(s)
    c.worker(s, "Соколов", "+70000000001")
    c.voice_start(s, "Инструктаж", [s["workers"][0]["id"]], "start")
    c.close_session(s)
    assert s["campaigns"][0]["status"] == "stopped"
    assert s["campaigns"][0]["calls"][0]["result"] == "unconfirmed"


def test_resume_stopped_series_skips_connected_and_preserves_pending():
    s = {}
    c.init(s)
    for name, phone in [("Соколов", "+70000000001"), ("Кузнецов", "+70000000002"), ("Орлов", "+70000000003")]:
        c.worker(s, name, phone)
    ids = [w["id"] for w in s["workers"]]
    cid = c.voice_start(s, "Инструктаж", ids, "resume")
    c.voice_event(s, cid, "Соколов. Да, я буду.", ids[0])
    c.stop(s, cid)
    camp = s["campaigns"][0]
    assert camp["resumable"] and camp["calls"][1]["color"] == "yellow"
    c.resume_voice(s, cid)
    assert camp["current_index"] == 2 and camp["status"] == "running"
    c.voice_event(s, cid, "Орлов. Да, я буду.", ids[2])
    assert camp["status"] == "completed"
    assert camp["calls"][0]["result"] == "confirmed"
