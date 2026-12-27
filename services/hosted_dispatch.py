"""Serverless dispatch. Persist a claim before contacting the phone provider."""
import os
from services.store import transaction, StorageConflict
from services import telephony_campaign as phone
from services.campaign import init
from services.voximplant import Voximplant


def dispatch_once():
    if os.getenv("ENABLE_REAL_CALLS") != "1":
        return
    try:
        with transaction() as state:
            init(state)
            job = phone.claim(state)
    except StorageConflict:
        return
    if not job:
        return
    try:
        provider_id = Voximplant().start(job["phone"], job["correlation_id"], reviewed=True)
        error = None
    except Exception as exc:
        provider_id, error = None, type(exc).__name__
    # An ambiguous provider response must never cause a second call.
    for attempt in range(4):
        try:
            with transaction() as state:
                phone.dispatch_result(state, job["correlation_id"], provider_id=provider_id, error=error)
            return
        except StorageConflict:
            if attempt == 3:
                raise
