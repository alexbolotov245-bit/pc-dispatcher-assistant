import os
from fastapi.testclient import TestClient

def test_api(tmp_path,monkeypatch):
    monkeypatch.setenv("SQLITE_PATH",str(tmp_path/"state.db"))
    from app import app
    with TestClient(app) as client:
        assert client.get("/healthz").status_code==200
        assert client.get("/readyz").status_code==200
        assert client.get("/").status_code==200
        assert client.get("/demo.js").status_code==200
        assert client.post("/api/v1/action",json={"op":"demo"}).status_code==200
        state=client.get("/api/v1/state").json()
        ids=[w["id"] for w in state["workers"]]
        r=client.post("/api/v1/action",headers={"Idempotency-Key":"test"},json={"op":"start","message":"Проверка","ids":ids})
        assert r.status_code==200
        assert client.post("/api/v1/action",json={"op":"stop","id":r.json()["campaigns"][0]["id"]}).status_code==200
    with TestClient(app) as client:
        assert client.get("/api/v1/state").json()["campaigns"][0]["status"]=="stopped"

