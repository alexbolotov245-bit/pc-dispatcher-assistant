import json
from pathlib import Path
from fastapi.testclient import TestClient
from services.dialogue_api import app as dialogue
from services.orchestrator_api import app as orchestrator
from services.gateway_events import app as gateway
from app import app

def test_contract_paths():
    for instance,file in [(app,"api-v1.json"),(dialogue,"dialogue-v1.json"),(orchestrator,"orchestrator-v1.json"),(gateway,"gateway-v1.json")]:
        saved=json.loads((Path("contracts")/file).read_text(encoding="utf8"))
        assert saved["paths"].keys()==instance.openapi()["paths"].keys()
        for path,methods in saved["paths"].items():
            assert methods.keys()==instance.openapi()["paths"][path].keys()

def test_dialogue_contract():
    with TestClient(dialogue) as c:
        r=c.post("/api/v1/classify",json={"text":"Нет"})
        assert r.status_code==200
        assert r.json()=={"label":"no","color":"yellow","result":"negative"}
        assert c.post("/api/v1/classify",json={}).status_code==422

