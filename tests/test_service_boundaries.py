"""Real HTTP integration on temporary ports and an isolated database."""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from contextlib import contextmanager

from fastapi.testclient import TestClient
from services import dialogue_client
from services.dialogue_api import app as dialogue_app
from services.orchestrator_api import app as orchestrator_app


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def serve(module, port, env):
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", module, "--host", "127.0.0.1", "--port", str(port)],
        env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError("Service exited before becoming ready")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=1):
                    break
            except OSError:
                time.sleep(.1)
        else:
            raise RuntimeError("Service did not start")
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)


def test_http_boundaries_and_failure(tmp_path, monkeypatch):
    from app import app
    dp, op = free_port(), free_port()
    token = "isolated-test-service-token"
    env = dict(os.environ, SQLITE_PATH=str(tmp_path / "state.db"),
               ORCHESTRATOR_TOKEN=token, DIALOGUE_URL=f"http://127.0.0.1:{dp}")
    for name in ("VERCEL", "DATABASE_URL", "OPERATOR_PASSWORD", "SESSION_SECRET"):
        env.pop(name, None)
    monkeypatch.setenv("ORCHESTRATOR_URL", f"http://127.0.0.1:{op}")
    monkeypatch.setenv("ORCHESTRATOR_TOKEN", token)
    with serve("services.dialogue_api:app", dp, env) as dialogue_process:
        with serve("services.orchestrator_api:app", op, env):
            with TestClient(orchestrator_app) as private:
                assert private.get("/api/v1/state").status_code == 401
            with TestClient(dialogue_app) as policy:
                assert policy.post("/api/v1/classify-for-worker", json={
                    "text": "Соколов. Да, я буду", "name": "Соколов", "phrase": "Да, я буду"
                }).json()["value"] == "yes"
            with TestClient(app) as web:
                request_id = "b07f2136-492b-419d-9a5c-561b8e92ee00"
                traced = web.get("/api/v1/state", headers={"X-Request-ID": request_id})
                assert traced.headers["X-Request-ID"] == request_id
                added = web.post("/api/v1/action", json={"op": "add", "name": "Соколов", "phone": "+70000000001"})
                wid = added.json()["workers"][0]["id"]
                add_body = {"op": "add", "name": "Орлов", "phone": "+70000000002"}
                add_key = {"Idempotency-Key": "isolated-add"}
                assert web.post("/api/v1/action", json=add_body, headers=add_key).status_code == 200
                replay = web.post("/api/v1/action", json=add_body, headers=add_key)
                assert len(replay.json()["workers"]) == 2
                conflict = web.post("/api/v1/action", json={"op": "delete", "id": wid}, headers=add_key)
                assert conflict.status_code == 409
                assert conflict.json()["error"]["code"] == "conflict"
                body = {"op": "voice_start", "ids": [wid], "message": "Инструктаж"}
                headers = {"Idempotency-Key": "isolated-start"}
                started = web.post("/api/v1/action", json=body, headers=headers)
                assert started.status_code == 200, started.text
                cid = started.json()["campaigns"][0]["id"]
                result = web.post("/api/v1/action", json={"op": "voice_event", "id": cid,
                    "worker_id": wid, "event_id": "answer-1", "message": "Соколов. Да, я буду"})
                assert result.json()["campaigns"][0]["calls"][0]["result"] == "confirmed"
                dialogue_process.terminate()
                dialogue_process.wait(timeout=10)
                failed = web.post("/api/v1/action", json=body, headers={"Idempotency-Key": "after-outage"})
                assert failed.status_code == 503
                assert len(web.get("/api/v1/state").json()["campaigns"]) == 1
    with serve("services.orchestrator_api:app", op, env):
        with TestClient(app) as web:
            assert web.get("/api/v1/state").json()["campaigns"][0]["id"] == cid
