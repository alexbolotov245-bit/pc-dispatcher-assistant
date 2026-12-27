"""Signed VoxEngine ingress for the embedded deployment."""
import json
import os
from fastapi import APIRouter, HTTPException, Request
from services.gateway_events import verified_body
from services.store import transaction
from services import campaign, telephony_campaign
from services.hosted_dispatch import dispatch_once

router = APIRouter()


def enabled():
    if os.getenv("DISPATCHER_EMBEDDED") != "1":
        raise HTTPException(503, "Embedded gateway unavailable")


@router.post("/api/v1/bootstrap")
async def bootstrap(req: Request):
    enabled()
    raw = await verified_body(req)
    try:
        correlation_id = json.loads(raw)["correlation_id"]
        if not isinstance(correlation_id, str) or len(correlation_id) > 80:
            raise ValueError()
        with transaction() as state:
            campaign.init(state)
            return telephony_campaign.bootstrap(state, correlation_id)
    except (ValueError, KeyError, TypeError):
        raise HTTPException(404, "Call not found")


@router.post("/api/v1/events")
async def event(req: Request):
    enabled()
    raw = await verified_body(req)
    try:
        body = json.loads(raw)
        with transaction() as state:
            campaign.init(state)
            accepted = telephony_campaign.event(state, body)
            found = telephony_campaign.locate(state, body.get("correlation_id"))
            finished = bool(found and found[1].get("result"))
            result = found[1].get("result") if found else None
        if body.get("type") == "ended" and accepted:
            dispatch_once()
        return {"accepted": accepted, "finished": finished, "result": result}
    except (ValueError, KeyError, TypeError):
        raise HTTPException(409, "Event rejected")


@router.post("/api/v1/control")
async def control(req: Request):
    enabled()
    raw = await verified_body(req)
    try:
        correlation_id = json.loads(raw)["correlation_id"]
        with transaction() as state:
            campaign.init(state)
            found = telephony_campaign.locate(state, correlation_id)
            active = bool(found and found[0]["status"] == "running"
                          and not found[0].get("stop_after_current")
                          and found[1].get("correlation_id") == correlation_id)
        return {"active": active}
    except (ValueError, KeyError, TypeError):
        raise HTTPException(400, "Invalid control request")
