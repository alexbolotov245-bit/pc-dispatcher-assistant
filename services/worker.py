"""Restart-safe simulation worker. Run alongside web for autonomous local progress."""
import time, os, signal
from services.store import transaction
from services.campaign import init, tick
from services import telephony_campaign as phone
from services.voximplant import Voximplant
from services.dialogue_client import DialogueUnavailable

running=True
def stop(*_):
    global running
    running=False

if __name__=="__main__":
    signal.signal(signal.SIGTERM,stop)
    signal.signal(signal.SIGINT,stop)
    while running:
        try:
            with transaction() as state:
                init(state)
                tick(state)
                job = phone.claim(state) if os.getenv("ENABLE_REAL_CALLS")=="1" else None
            if job:
                try:
                    provider_id=Voximplant().start(job["phone"],job["correlation_id"],reviewed=True)
                    with transaction() as state:
                        phone.dispatch_result(state,job["correlation_id"],provider_id=provider_id)
                except Exception as exc:
                    # A timeout may mean the call was already placed. Never auto-retry.
                    with transaction() as state:
                        phone.dispatch_result(state,job["correlation_id"],error=type(exc).__name__)
        except DialogueUnavailable:
            print("Dialogue unavailable; retrying", flush=True)
        time.sleep(1)

