import io
import json
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import app
from services.voice_lab import session_config


def test_voice_lab_requires_configuration_and_consent(monkeypatch):
    monkeypatch.setenv("VOICE_LAB_ENABLED", "1")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    with TestClient(app) as client:
        assert client.get("/voice-lab").status_code == 200
        assert client.get("/api/v1/voice-lab/config").json()["configured"] is False
        assert client.post("/api/v1/voice-lab/session", content="v=0").status_code == 400
        assert client.post("/api/v1/voice-lab/session", content="v=0",
                           headers={"X-Voice-Consent":"yes"}).status_code == 503


def test_voice_lab_provider_request_and_interrupt_settings(monkeypatch):
    monkeypatch.setenv("VOICE_LAB_ENABLED", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    config = session_config()
    assert config["audio"]["input"]["turn_detection"]["interrupt_response"] is True
    assert config["audio"]["input"]["turn_detection"]["create_response"] is True
    assert config["audio"]["output"]["voice"] == "cedar"
    assert "не более трёх раз" in config["instructions"]
    assert "явный отказ" in config["instructions"]

    def fake_open(request, timeout):
        assert request.full_url == "https://api.openai.com/v1/realtime/calls"
        assert b'name="sdp"' in request.data and b'name="session"' in request.data
        assert b'"interrupt_response": true' in request.data
        assert b'"voice": "sage"' in request.data
        return io.BytesIO(b"v=0\\r\\nanswer")

    with patch("urllib.request.urlopen", fake_open), TestClient(app) as client:
        r = client.post("/api/v1/voice-lab/session", content="v=0\\r\\no=test",
                        headers={"X-Voice-Consent":"yes", "X-Voice-Choice":"sage"})
        assert r.status_code == 200
        assert r.content.startswith(b"v=0")
        assert r.headers["X-Selected-Voice"] == "sage"
        assert client.post("/api/v1/voice-lab/session", content="v=0\\r\\no=test",
                           headers={"X-Voice-Consent":"yes", "X-Voice-Choice":"invalid"}).status_code == 400


def test_voice_lab_disabled(monkeypatch):
    monkeypatch.delenv("VOICE_LAB_ENABLED", raising=False)
    with TestClient(app) as client:
        assert client.get("/voice-lab").status_code == 404


def test_dispatcher_voice_uses_current_recipient_and_snapshot(monkeypatch):
    monkeypatch.setenv("VOICE_LAB_ENABLED", "1")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    call={"worker":{"id":"worker-1","name":"Соколов"},"events":[{"stage":"Соединение · тест"}]}
    campaign={"id":"campaign-1","status":"running","mode":"voice","current_index":0,
              "calls":[call],"message":"Плановый инструктаж в 15:00.","phrase":"Да, я буду"}
    captured=[]
    def fake_create(sdp,voice,instructions):
        captured.append((sdp,voice,instructions))
        return b"v=0\r\nanswer"
    with patch("app.orchestration_request",return_value={"campaigns":[campaign]}), \
         patch("app.create_session",side_effect=fake_create),TestClient(app) as client:
        body={"sdp":"v=0\r\no=test","campaign_id":"campaign-1","worker_id":"worker-1"}
        assert client.post("/api/v1/dispatcher-voice/session",json=body).status_code==400
        assert client.post("/api/v1/dispatcher-voice/session",json={**body,"worker_id":"other"},
                           headers={"X-Voice-Consent":"yes"}).status_code==409
        response=client.post("/api/v1/dispatcher-voice/session",json=body,headers={"X-Voice-Consent":"yes"})
        assert response.status_code==200
        assert captured[0][1]=="cedar"
        assert "Соколов" in captured[0][2] and "Плановый инструктаж" in captured[0][2]
        assert "Да, я буду" in captured[0][2]
        assert client.get("/rail-designs").status_code==200
