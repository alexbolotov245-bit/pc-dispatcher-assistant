import sys
from types import SimpleNamespace
from services.voximplant import Voximplant

def test_service_account_start(monkeypatch):
    calls=[]
    class API:
        def __init__(self, credentials_file_path):
            assert credentials_file_path=="test-credentials.json"
        def start_scenarios(self, **kwargs):
            calls.append(kwargs)
            return {"result": 1}
    monkeypatch.setitem(sys.modules,"voximplant.apiclient",SimpleNamespace(VoximplantAPI=API))
    monkeypatch.setenv("ENABLE_REAL_CALLS","1")
    monkeypatch.setenv("VOX_CREDENTIALS_FILE","test-credentials.json")
    monkeypatch.setenv("VOX_RULE_ID","123")
    assert Voximplant().start("+70000000000","test",reviewed=True)==1
    assert calls==[{"rule_id":123,"script_custom_data":"test"}]
