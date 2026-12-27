"""Public signed VoxEngine ingress; orchestrator owns the durable event inbox."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request as UrlRequest, urlopen
from fastapi import FastAPI, Request, HTTPException
from services.voximplant import verify_gateway_event

app = FastAPI(title="Telephony gateway", version="1.0.0")

def forward(path, body):
    url = os.environ["ORCHESTRATOR_URL"].rstrip("/") + path
    request = UrlRequest(url, data=body, headers={"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["ORCHESTRATOR_TOKEN"]})
    with urlopen(request, timeout=10) as response:
        return json.load(response)

@app.get("/healthz")
def live():
    return {"status": "live"}

@app.get("/readyz")
def ready():
    if len(os.getenv("GATEWAY_SECRET", "")) < 32 or not os.getenv("ORCHESTRATOR_URL") or not os.getenv("ORCHESTRATOR_TOKEN"):
        raise HTTPException(503, "Configuration required")
    return {"status": "ready"}

async def verified_body(req):
    raw = await req.body()
    if len(raw) > 65536:
        raise HTTPException(413, "Payload too large")
    if not verify_gateway_event(raw, req.headers.get("x-event-time"), req.headers.get("x-event-signature"), os.getenv("GATEWAY_SECRET", "")):
        raise HTTPException(401, "Invalid signature")
    return raw

@app.post("/api/v1/bootstrap")
async def bootstrap(req: Request):
    raw = await verified_body(req)
    try:
        correlation_id = json.loads(raw)["correlation_id"]
        if not isinstance(correlation_id, str) or len(correlation_id) > 80:
            raise ValueError()
        url = os.environ["ORCHESTRATOR_URL"].rstrip("/") + "/api/v1/telephony/bootstrap/" + correlation_id
        request = UrlRequest(url, headers={"Authorization": "Bearer " + os.environ["ORCHESTRATOR_TOKEN"]})
        with urlopen(request, timeout=10) as response:
            return json.load(response)
    except (KeyError, ValueError, TypeError):
        raise HTTPException(400, "Invalid bootstrap request")
    except HTTPError as exc:
        raise HTTPException(exc.code, "Bootstrap rejected by orchestrator")
    except (OSError, URLError):
        raise HTTPException(503, "Orchestrator unavailable")

@app.post("/api/v1/events")
async def event(req: Request):
    raw = await verified_body(req)
    try:
        return forward("/api/v1/telephony/events", raw)
    except HTTPError as exc:
        raise HTTPException(exc.code, "Event rejected by orchestrator")
    except (OSError, URLError):
        raise HTTPException(503, "Orchestrator unavailable")
