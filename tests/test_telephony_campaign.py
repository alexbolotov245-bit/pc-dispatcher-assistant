import copy
import hashlib
import hmac
import json
import time
import pytest
from fastapi.testclient import TestClient
from services import campaign, telephony_campaign as phone
from services.gateway_events import app as gateway
from services import gateway_events


def setup(monkeypatch):
    monkeypatch.setattr(campaign, "script", lambda *_: [])
    state = {}
    campaign.init(state)
    campaign.worker(state, "Соколов", "+70000000001")
    campaign.worker(state, "Орлов", "+70000000002")
    return state


def test_review_snapshot_and_sequential_calls(monkeypatch):
    state = setup(monkeypatch)
    ids = [w["id"] for w in state["workers"]]
    review = phone.prepare(state, "Инструктаж", ids, "Да, я буду")
    state["workers"][0]["phone"] = "+70000000003"
    with pytest.raises(ValueError, match="изменился"):
        phone.confirm(state, review, "k1")
    state["workers"][0]["phone"] = "+70000000001"
    review = phone.prepare(state, "Инструктаж", ids, "Да, я буду")
    cid = phone.confirm(state, review, "k2")
    camp = state["campaigns"][0]
    assert camp["id"] == cid and camp["mode"] == "phone"
    first = phone.claim(state)
    assert first["phone"] == "+70000000001"
    assert phone.claim(state) is None
    phone.dispatch_result(state, first["correlation_id"], provider_id="test-session")
    def event(kind, number, **extra):
        return {"event_id": str(number), "correlation_id": first["correlation_id"], "type": kind, **extra}
    assert phone.event(state, event("connected", 1))
    assert phone.event(state, event("worker", 2, text="Соколов, да, я буду"))
    assert not phone.event(state, event("worker", 2, text="Соколов, да, я буду"))
    with pytest.raises(ValueError, match="Конфликт"):
        phone.event(state, event("worker", 2, text="Нет"))
    phone.event(state, event("ended", 3))
    assert camp["calls"][0]["result"] == "confirmed"
    second = phone.claim(state)
    assert second["phone"] == "+70000000002"
    phone.dispatch_result(state, second["correlation_id"], error="TimeoutError")
    assert phone.claim(state) is None  # ambiguous dispatch must never redial
    assert camp["calls"][1]["dispatch"] == "uncertain"


def test_unconnected_and_stop(monkeypatch):
    state = setup(monkeypatch)
    review = phone.prepare(state, "Вопрос", [w["id"] for w in state["workers"]], "Да, я буду")
    cid = phone.confirm(state, review, "k3")
    job = phone.claim(state)
    campaign.stop(state, cid)
    camp = state["campaigns"][0]
    assert camp["stop_after_current"] and camp["status"] == "running"
    assert camp["calls"][1]["result"] == "stopped"
    phone.event(state, {"event_id": "end", "correlation_id": job["correlation_id"], "type": "ended", "reason": "connection_failed"})
    assert camp["status"] == "stopped"
    assert camp["calls"][0]["result"] == "not_connected"


def test_provider_failure_reason_is_preserved(monkeypatch):
    state = setup(monkeypatch)
    review = phone.prepare(state, "Вопрос", [state["workers"][0]["id"]], "Да, я буду")
    phone.confirm(state, review, "failure-test")
    job = phone.claim(state)
    phone.event(state, {"event_id": "failure", "correlation_id": job["correlation_id"],
                        "type": "ended", "reason": "provider_failed_403"})
    call = state["campaigns"][0]["calls"][0]
    assert call["result"] == "not_connected"
    assert call["reason"] == "provider_failed_403"


def test_three_unclear_answers_end_confirmation_attempts(monkeypatch):
    state = setup(monkeypatch)
    review = phone.prepare(state, "Вопрос", [state["workers"][0]["id"]], "Да, я буду")
    phone.confirm(state, review, "attempt-limit")
    job = phone.claim(state)
    cid = job["correlation_id"]
    phone.event(state, {"event_id": "connected", "correlation_id": cid, "type": "connected"})
    for i in range(3):
        phone.event(state, {"event_id": str(i), "correlation_id": cid, "type": "worker", "text": "Что случилось?"})
    call = state["campaigns"][0]["calls"][0]
    assert call["result"] == "unconfirmed"
    assert call["reason"] == "confirmation_attempts_exhausted"
    phone.event(state, {"event_id": "ended", "correlation_id": cid, "type": "ended"})
    assert state["campaigns"][0]["status"] == "completed"


def test_gateway_rejects_unsigned(monkeypatch):
    monkeypatch.setenv("GATEWAY_SECRET", "x" * 32)
    with TestClient(gateway) as client:
        assert client.post("/api/v1/events", json={}).status_code == 401


def test_gateway_forwards_valid_signature(monkeypatch):
    secret = "x" * 32
    monkeypatch.setenv("GATEWAY_SECRET", secret)
    forwarded = []
    monkeypatch.setattr(gateway_events, "forward", lambda path, raw: forwarded.append((path, raw)) or {"accepted": True})
    raw = b'{"event_id":"test"}'
    stamp = str(int(time.time()))
    sig = hmac.new(secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    with TestClient(gateway) as client:
        response = client.post("/api/v1/events", content=raw, headers={"X-Event-Time": stamp, "X-Event-Signature": sig})
    assert response.json() == {"accepted": True}
    assert forwarded == [("/api/v1/telephony/events", raw)]


def test_gateway_preserves_upstream_rejection(monkeypatch):
    from urllib.error import HTTPError
    secret = "x" * 32
    monkeypatch.setenv("GATEWAY_SECRET", secret)
    def reject(path, raw):
        raise HTTPError(path, 409, "Conflict", {}, None)
    monkeypatch.setattr(gateway_events, "forward", reject)
    raw = b'{"event_id":"test"}'
    stamp = str(int(time.time()))
    sig = hmac.new(secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    with TestClient(gateway) as client:
        response = client.post("/api/v1/events", content=raw, headers={"X-Event-Time": stamp, "X-Event-Signature": sig})
    assert response.status_code == 409
