"""Management API adapter. No calls are made by importing this module."""
import os, re, json, time, hmac, hashlib, tempfile
from contextlib import contextmanager
from urllib.request import Request, urlopen
from urllib.parse import urlencode

class Voximplant:
    def __init__(self, transport=urlopen):
        self.transport=transport

    def start(self, phone, correlation_id, *, reviewed=False):
        if not reviewed or os.getenv("ENABLE_REAL_CALLS")!="1":
            raise PermissionError("Explicit operator review and real-call enablement required")
        if not re.fullmatch(r"\+[1-9]\d{9,14}",phone):
            raise ValueError("Invalid phone")
        credentials=os.getenv("VOX_CREDENTIALS_FILE")
        if os.getenv("VOX_CREDENTIALS_JSON"):
            with vox_credentials_file() as path:
                return self._start_sdk(path, correlation_id)
        if credentials:
            return self._start_sdk(credentials, correlation_id)
        key=os.environ["VOX_API_KEY"]
        account=os.environ["VOX_ACCOUNT_ID"]
        rule=os.environ["VOX_RULE_ID"]
        body=urlencode({"api_key":key,"account_id":account,"rule_id":rule,
            "script_custom_data":correlation_id}).encode()
        req=Request("https://api.voximplant.com/platform_api/StartScenarios/",data=body)
        # Never retry an ambiguous network failure automatically.
        with self.transport(req,timeout=15) as response:
            data=json.load(response)
        if data.get("error") or not data.get("result"):
            raise RuntimeError("Voximplant rejected request")
        return data["result"]

    def _start_sdk(self, path, correlation_id):
        from voximplant.apiclient import VoximplantAPI
        options = {"endpoint": os.environ["VOX_API_HOST"]} if os.getenv("VOX_API_HOST") else {}
        api = VoximplantAPI(credentials_file_path=path, **options)
        result = api.start_scenarios(rule_id=int(os.environ["VOX_RULE_ID"]), script_custom_data=correlation_id)
        if not result.get("result"):
            raise RuntimeError("Voximplant rejected request")
        return result["result"]


@contextmanager
def vox_credentials_file():
    # The SDK accepts a file path. Keep the secret in the temporary directory only.
    value = os.environ["VOX_CREDENTIALS_JSON"]
    json.loads(value)
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "credentials.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(value)
        yield path

def verify_gateway_event(raw, timestamp, signature, secret, now=None):
    """Our gateway HMAC contract, not Voximplant native callback authentication."""
    if not secret or len(secret)<32:
        return False
    try:
        if abs((time.time() if now is None else now)-int(timestamp))>300:
            return False
    except (TypeError,ValueError):
        return False
    expected=hmac.new(secret.encode(),str(timestamp).encode()+b"."+raw,hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected,signature or "")

def accept_gateway_event(inbox, event):
    """Call inside the storage transaction. Reject conflicting event IDs."""
    for key in ("event_id","event_type","producer","occurred_at","aggregate_id","aggregate_version","correlation_id","payload"):
        if key not in event: raise ValueError("Incomplete event")
    if event.get("schema_version")!="1.0": raise ValueError("Unsupported version")
    key=event["event_id"]
    digest=hashlib.sha256(json.dumps(event,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    if key in inbox:
        if inbox[key]!=digest: raise ValueError("Event ID conflict")
        return False
    inbox[key]=digest
    return True

