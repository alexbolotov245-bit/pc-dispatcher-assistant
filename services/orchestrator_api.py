"""Owns campaign state, recipients and history. Private versioned API."""
import hmac
import os
import hashlib
import json
from fastapi import FastAPI, Request, HTTPException, Header
from services import campaign as c
from services import telephony_campaign as phone
from services.commands import Action
from services.dialogue_client import DialogueUnavailable
from services.store import transaction
from services.tracing import install_trace

app = FastAPI(title="Call orchestration", version="1.0.0")
install_trace(app)


def guard_internal(req):
    token = os.getenv("ORCHESTRATOR_TOKEN", "")
    if not token or not hmac.compare_digest(req.headers.get("authorization", ""), "Bearer " + token):
        raise HTTPException(401, "Unauthorized service")


@app.get("/healthz")
def live():
    return {"status": "live"}


@app.get("/readyz")
def ready():
    try:
        if not os.getenv("ORCHESTRATOR_TOKEN"):
            raise RuntimeError("Service token required")
        with transaction():
            pass
        url = os.getenv("DIALOGUE_URL")
        if not url:
            raise RuntimeError("Dialogue URL required")
        import urllib.request
        with urllib.request.urlopen(url.rstrip("/") + "/readyz", timeout=3):
            pass
    except Exception:
        raise HTTPException(503, "Dependency unavailable")
    return {"status": "ready"}


def read_state():
    try:
        with transaction() as s:
            c.init(s)
            c.tick(s)
            return c.public(s)
    except DialogueUnavailable as exc:
        raise HTTPException(503, str(exc))


@app.get("/api/v1/state")
def state(req: Request):
    guard_internal(req)
    return read_state()


@app.post("/api/v1/action")
def action(req: Request, body: Action, idempotency_key: str = Header(..., alias="Idempotency-Key", max_length=128)):
    guard_internal(req)
    if not idempotency_key:
        raise HTTPException(400, "Idempotency-Key required")
    return execute_action(body, idempotency_key)


@app.get("/api/v1/telephony/bootstrap/{correlation_id}")
def telephony_bootstrap(correlation_id: str, req: Request):
    guard_internal(req)
    with transaction() as s:
        c.init(s)
        try:
            return phone.bootstrap(s, correlation_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc))


@app.post("/api/v1/telephony/events")
def telephony_event(req: Request, body: dict):
    guard_internal(req)
    with transaction() as s:
        c.init(s)
        try:
            return {"accepted": phone.event(s, body)}
        except ValueError as exc:
            raise HTTPException(409, str(exc))


def execute_action(body: Action, key=None):
    try:
        b = body.model_dump(exclude_none=True)
        with transaction() as s:
            c.init(s)
            digest = hashlib.sha256(json.dumps(b, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            commands = s.setdefault("command_keys", {})
            if key:
                if len(key) > 128:
                    raise HTTPException(400, "Invalid idempotency key")
                if key in commands:
                    if commands[key] != digest:
                        raise HTTPException(409, "Idempotency key conflict")
                    prior=c.public(s)
                    if b.get("op")=="phone_prepare" and s.get("real_review"):
                        review=s["real_review"]
                        prior["phone_review"]={"id":review["id"],"expires":review["expires"],**review["snapshot"]}
                    return prior
            c.tick(s)
            op = b.get("op")
            if op=="add":
                c.worker(s,str(b.get("name","")),str(b.get("phone","")),b.get("scenario","yes"))
            elif op=="delete":
                s["workers"] = [w for w in s["workers"] if w["id"]!=b.get("id")]
            elif op=="scenario":
                from services.dialogue_client import SCENARIOS
                if b.get("scenario") not in SCENARIOS: raise ValueError("Неизвестный сценарий")
                next(w for w in s["workers"] if w["id"]==b["id"])["scenario"]=b["scenario"]
            elif op=="start":
                c.start(s,str(b.get("message","")),b.get("ids",[]),key,b["phrase"])
            elif op=="voice_start":
                c.voice_start(s,b["message"],b["ids"],key,b["phrase"],b["dial_attempts"])
            elif op=="phone_prepare":
                review_id=phone.prepare(s,b["message"],b["ids"],b["phrase"],b["dial_attempts"])
                result=c.public(s)
                result["phone_review"]={"id":review_id,"expires":s["real_review"]["expires"],**s["real_review"]["snapshot"]}
                if key: commands[key]=digest
                return result
            elif op=="phone_confirm":
                if (os.getenv("ENABLE_REAL_CALLS")!="1"
                    or not os.getenv("VOX_RULE_ID")
                    or not (os.getenv("VOX_CREDENTIALS_JSON") or os.getenv("VOX_CREDENTIALS_FILE") or all(os.getenv(k) for k in ("VOX_API_KEY","VOX_ACCOUNT_ID")))
                    or not os.getenv("GATEWAY_PUBLIC_URL", "").startswith("https://")
                    or len(os.getenv("GATEWAY_SECRET", ""))<32):
                    raise ValueError("Телефония не настроена на сервере")
                phone.confirm(s,b.get("review_id"),key)
            elif op=="voice_retry":
                c.voice_retry(s,key,b["dial_attempts"])
            elif op=="voice_event":
                c.voice_event(s,b["id"],b["message"],b.get("worker_id"),b.get("event_id"),b.get("external_dialogue",False))
            elif op=="voice_assistant_event":
                c.voice_assistant_event(s,b["id"],b["message"],b["worker_id"],b["event_id"])
            elif op=="voice_timeout":
                c.voice_timeout(s,b["id"],b.get("worker_id"))
            elif op=="voice_cancel":
                c.voice_cancel(s,b["id"],b.get("worker_id"))
            elif op=="stop":
                c.stop(s,b["id"])
            elif op=="resume_voice":
                c.resume_voice(s,b["id"])
            elif op=="close_session":
                if any(x.get("mode")=="phone" and x["status"]=="running" and x["calls"][x["current_index"]].get("dispatch")!="pending" for x in s["campaigns"]):
                    raise ValueError("Дождитесь завершения текущего телефонного вызова")
                c.close_session(s)
            elif op=="clear":
                if any(x["status"]=="running" for x in s["campaigns"]): raise ValueError("Сначала остановите кампанию")
                s["campaigns"]=[]
                s["keys"]={}
                s["sessions"]=[]
                s["active_session"]=None
            elif op=="demo":
                if s["workers"]: raise ValueError("Список уже заполнен")
                for name,num,scenario in [("Соколов","00000000001","yes"),("Кузнецов","00000000002","repeat"),("Орлов","00000000003","no"),("Морозов","00000000004","delayed_connection")]:
                    c.worker(s,name,"+7"+num,scenario)
            else: raise ValueError("Неизвестная операция")
            if key:
                commands[key] = digest
            return c.public(s)
    except DialogueUnavailable as exc:
        raise HTTPException(503, str(exc))
    except ValueError as exc:
        raise HTTPException(400,str(exc))
    except (TypeError, KeyError, StopIteration):
        raise HTTPException(400,"Проверьте данные и состояние кампании")


