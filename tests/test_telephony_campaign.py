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


def test_explicit_refusal_never_redials(monkeypatch):
    state = setup(monkeypatch)
    review = phone.prepare(state, "Инструктаж", [state["workers"][0]["id"]], "Да, я буду", 3)
    phone.confirm(state, review, "refusal")
    job = phone.claim(state)
    cid = job["correlation_id"]
    phone.event(state, {"event_id": "connected", "correlation_id": cid, "type": "connected"})
    phone.event(state, {"event_id": "refusal", "correlation_id": cid, "type": "worker",
                        "text": "Нет, меня не будет."})
    phone.event(state, {"event_id": "ended", "correlation_id": cid, "type": "ended"})
    call = state["campaigns"][0]["calls"][0]
    assert call["result"] == "negative"
    assert call["dial_count"] == 1
    assert state["campaigns"][0]["status"] == "completed"
    assert phone.claim(state) is None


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
    assert camp["stop_after_current"] and camp["status"] == "stopped"
    assert camp["calls"][1]["result"] == "stopped"
    assert camp["calls"][0]["result"] == "stopped"
    assert phone.claim(state) is None
    with pytest.raises(ValueError, match="неактивен"):
        phone.bootstrap(state, job["correlation_id"])
    with pytest.raises(ValueError, match="завершён"):
        phone.event(state, {"event_id": "end", "correlation_id": job["correlation_id"], "type": "ended"})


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
    review = phone.prepare(state, "Вопрос", [state["workers"][0]["id"]], "Да, я буду", dial_attempts=1)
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


def test_phone_retries_until_confirmed_or_limit(monkeypatch):
    state = setup(monkeypatch)
    review = phone.prepare(state, "Вопрос", [w["id"] for w in state["workers"]], "Да, я буду", 3)
    phone.confirm(state, review, "retry-test")
    camp = state["campaigns"][0]
    for attempt in range(3):
        job = phone.claim(state)
        assert job["phone"] == "+70000000001"
        cid = job["correlation_id"]
        phone.dispatch_result(state, cid, provider_id="simulated")
        end = {"event_id": "end-" + str(attempt), "correlation_id": cid,
               "type": "ended", "reason": "connection_failed"}
        assert phone.event(state, end)
        assert not phone.event(state, end)  # duplicate webhook cannot advance the queue
        if attempt < 2:
            assert camp["current_index"] == 0
            with pytest.raises(ValueError):
                phone.bootstrap(state, cid)
    assert camp["calls"][0]["result"] == "not_connected"
    assert camp["calls"][0]["dial_count"] == 3
    assert len(camp["calls"][0]["attempt_history"]) == 2
    job = phone.claim(state)
    assert job["phone"] == "+70000000002"
    cid = job["correlation_id"]
    phone.event(state, {"event_id": "connected", "correlation_id": cid, "type": "connected"})
    phone.event(state, {"event_id": "yes", "correlation_id": cid, "type": "worker", "text": "Орлов, да, я буду"})
    phone.event(state, {"event_id": "done", "correlation_id": cid, "type": "ended"})
    assert camp["status"] == "completed"
    assert camp["calls"][1]["dial_count"] == 1
    assert phone.claim(state) is None


def test_no_retry_on_refusal_or_stop(monkeypatch):
    state = setup(monkeypatch)
    review = phone.prepare(state, "Вопрос", [state["workers"][0]["id"]], "Да, я буду", 3)
    phone.confirm(state, review, "refusal")
    cid = phone.claim(state)["correlation_id"]
    phone.event(state, {"event_id": "c", "correlation_id": cid, "type": "connected"})
    phone.event(state, {"event_id": "n", "correlation_id": cid, "type": "worker", "text": "Нет"})
    phone.event(state, {"event_id": "e", "correlation_id": cid, "type": "ended"})
    assert state["campaigns"][0]["status"] == "completed"
    assert phone.claim(state) is None


def test_connected_without_confirmation_retries_on_new_call(monkeypatch):
    state = setup(monkeypatch)
    review = phone.prepare(state, "Вопрос", [state["workers"][0]["id"]], "Да, я буду", 3)
    phone.confirm(state, review, "unconfirmed-retry")
    first = phone.claim(state)["correlation_id"]
    phone.event(state, {"event_id": "c1", "correlation_id": first, "type": "connected"})
    phone.event(state, {"event_id": "e1", "correlation_id": first, "type": "ended"})
    call = state["campaigns"][0]["calls"][0]
    assert call["attempt_history"][0]["result"] == "unconfirmed"
    second = phone.claim(state)["correlation_id"]
    assert second != first and call["dial_count"] == 2
    phone.dispatch_result(state, first, error="late response")
    assert call["dispatch"] == "sending"
    phone.event(state, {"event_id": "c2", "correlation_id": second, "type": "connected"})
    phone.event(state, {"event_id": "y2", "correlation_id": second, "type": "worker",
                        "text": "Соколов, да, я буду"})
    phone.event(state, {"event_id": "e2", "correlation_id": second, "type": "ended"})
    assert call["result"] == "confirmed"
    assert state["campaigns"][0]["status"] == "completed"
    assert phone.claim(state) is None


def test_missing_transcription_redials_within_limit(monkeypatch):
    state = setup(monkeypatch)
    review = phone.prepare(state, "Вопрос", [state["workers"][0]["id"]], "Да, я буду", 3)
    phone.confirm(state, review, "transcription-test")
    cid = phone.claim(state)["correlation_id"]
    phone.event(state, {"event_id": "c", "correlation_id": cid, "type": "connected"})
    phone.event(state, {"event_id": "e", "correlation_id": cid, "type": "ended",
                       "reason": "transcription_unavailable"})
    call = state["campaigns"][0]["calls"][0]
    assert call["attempt_history"][0]["result"] == "unconfirmed"
    assert call["attempt_history"][0]["reason"] == "transcription_unavailable"
    assert phone.claim(state)["correlation_id"] != cid


@pytest.mark.parametrize("reason", ["model_quota_exhausted", "model_disconnected", "model_error"])
def test_model_failure_stops_campaign_without_redial(monkeypatch, reason):
    state = setup(monkeypatch)
    review = phone.prepare(state, "Вопрос", [w["id"] for w in state["workers"]], "Да, я буду", 3)
    phone.confirm(state, review, "model-failure")
    cid = phone.claim(state)["correlation_id"]
    phone.event(state, {"event_id": "c", "correlation_id": cid, "type": "connected"})
    phone.event(state, {"event_id": "e", "correlation_id": cid, "type": "ended", "reason": reason})
    camp = state["campaigns"][0]
    assert camp["status"] == "stopped"
    assert camp["calls"][0]["reason"] == reason
    assert camp["calls"][1]["result"] == "stopped"
    assert phone.claim(state) is None


def test_gateway_rejects_unsigned(monkeypatch):
    monkeypatch.setenv("GATEWAY_SECRET", "x" * 32)
    with TestClient(gateway) as client:
        assert client.post("/api/v1/events", json={}).status_code == 401


def test_embedded_control_checks_signature_and_stop(monkeypatch):
    from contextlib import nullcontext
    from app import app
    from services import hosted_gateway
    state = setup(monkeypatch)
    review = phone.prepare(state, "Вопрос", [state["workers"][0]["id"]], "Да, я буду")
    campaign_id = phone.confirm(state, review, "control-test")
    correlation = phone.claim(state)["correlation_id"]
    secret = "x" * 32
    monkeypatch.setenv("DISPATCHER_EMBEDDED", "1")
    monkeypatch.setenv("GATEWAY_SECRET", secret)
    monkeypatch.setattr(hosted_gateway, "transaction", lambda: nullcontext(state))
    raw = json.dumps({"correlation_id": correlation}).encode()
    stamp = str(int(time.time()))
    sig = hmac.new(secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256).hexdigest()
    headers = {"X-Event-Time": stamp, "X-Event-Signature": sig}
    with TestClient(app) as client:
        assert client.post("/api/v1/control", content=raw).status_code == 401
        assert client.post("/api/v1/control", content=raw, headers=headers).json() == {"active": True}
        campaign.stop(state, campaign_id)
        assert client.post("/api/v1/control", content=raw, headers=headers).json() == {"active": False}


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
