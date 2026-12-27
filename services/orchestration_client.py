"""Web adapter for the private orchestration API."""
import json
import os
import urllib.error
import urllib.request
import uuid
from fastapi import HTTPException
from services.commands import Action
from services.tracing import correlation_id


def orchestration_request(operation, body=None, key=None):
    if operation == "action" and not key:
        key = str(uuid.uuid4())
    if os.getenv("DISPATCHER_EMBEDDED") == "1":
        from services.orchestrator_api import read_state, execute_action
        return read_state() if operation == "state" else execute_action(Action(**body), key)
    url = os.getenv("ORCHESTRATOR_URL", "").rstrip("/")
    if not url:
        if os.getenv("VERCEL"):
            raise HTTPException(503, "Оркестратор не настроен")
        # Standalone development and unit tests only. Compose uses HTTP.
        from services.orchestrator_api import read_state, execute_action
        return read_state() if operation == "state" else execute_action(Action(**body), key)
    token = os.getenv("ORCHESTRATOR_TOKEN", "")
    if not token:
        raise HTTPException(503, "Не настроен доступ к оркестратору")
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json",
               "X-Request-ID": correlation_id()}
    if key:
        headers["Idempotency-Key"] = key
    data = json.dumps(body, ensure_ascii=False).encode() if body is not None else None
    req = urllib.request.Request(url + "/api/v1/" + operation, data=data, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        try:
            detail = json.load(exc).get("detail", "Ошибка оркестратора")
        except (ValueError, AttributeError):
            detail = "Ошибка оркестратора"
        raise HTTPException(exc.code if exc.code in (400, 409, 422, 503) else 503, detail) from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Оркестратор недоступен") from exc
