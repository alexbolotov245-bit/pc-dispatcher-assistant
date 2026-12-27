"""Durable, sequential PSTN dispatch. State is owned by the orchestrator."""
import hashlib
import json
import secrets
import time
from services import campaign as c
from services.dialogue_client import classify_for_worker, outcome
from services.dialogue import canonical_confirmation


def prepare(s, message, ids, phrase, dial_attempts=3):
    if not isinstance(dial_attempts, int) or not 1 <= dial_attempts <= 10:
        raise ValueError("Число попыток должно быть от 1 до 10")
    if not message.strip() or not ids or len(ids) != len(set(ids)):
        raise ValueError("Нужны сообщение и получатели")
    chosen = [w.copy() for w in s["workers"] if w["id"] in ids]
    if len(chosen) != len(ids):
        raise ValueError("Получатель не найден")
    if any(x["status"] == "running" for x in s["campaigns"]):
        raise ValueError("Сначала завершите текущий обзвон")
    snapshot = {"message": message, "phrase": phrase, "workers": chosen, "dial_attempts": dial_attempts}
    review_id = secrets.token_urlsafe(24)
    s["real_review"] = {"id": review_id, "expires": time.time() + 600, "snapshot": snapshot}
    return review_id


def confirm(s, review_id, key):
    review = s.pop("real_review", None)
    if not review or review["id"] != review_id or review["expires"] < time.time():
        raise ValueError("Просмотр получателей устарел. Проверьте список снова")
    snap = review["snapshot"]
    current = {w["id"]: w for w in s["workers"]}
    if any(current.get(w["id"]) != w for w in snap["workers"]):
        raise ValueError("Список получателей изменился. Проверьте его снова")
    if not key or len(key) > 128:
        raise ValueError("Требуется Idempotency-Key")
    if any(x["status"] == "running" for x in s["campaigns"]):
        raise ValueError("Кампания уже запущена")
    session = c.ensure_session(s, snap["message"])
    camp = {"id": c.uid(), "message": snap["message"], "phrase": snap["phrase"],
            "dial_attempts": snap.get("dial_attempts", 3),
            "created": time.time(), "status": "running", "mode": "phone", "calls": [],
            "session_id": session["id"], "current_index": 0, "seen_events": {}}
    for worker in snap["workers"]:
        camp["calls"].append({"worker": worker, "events": [], "stage": "Ожидание звонка", "color": "gray",
                              "result": None, "dispatch": "pending", "correlation_id": c.uid(),
                              "dial_count": 0, "attempt_history": []})
    s["campaigns"].insert(0, camp)
    session["campaign_ids"].append(camp["id"])
    return camp["id"]


def claim(s):
    for camp in s["campaigns"]:
        if camp.get("mode") != "phone" or camp["status"] != "running":
            continue
        call = camp["calls"][camp["current_index"]]
        if call["dispatch"] != "pending":
            return None
        # Commit before contacting the provider. An ambiguous failure is never retried.
        call["dispatch"] = "sending"
        call["dial_count"] = call.get("dial_count", 0) + 1
        call["stage"] = "Передача вызова провайдеру"
        c.voice_log(call, "Передача вызова провайдеру")
        return {"campaign_id": camp["id"], "correlation_id": call["correlation_id"], "phone": call["worker"]["phone"]}
    return None


def dispatch_result(s, correlation_id, provider_id=None, error=None):
    found = locate(s, correlation_id)
    if not found:
        return
    camp, call = found
    if call.get("correlation_id") != correlation_id or call["dispatch"] != "sending" or call.get("result"):
        return
    if error:
        call.update(dispatch="uncertain", stage="Статус отправки неизвестен", reason="provider_dispatch_uncertain", color="yellow")
        c.voice_log(call, "Статус отправки неизвестен")
    else:
        call.update(dispatch="submitted", provider_id=str(provider_id), stage="Набор номера", color="active")
        c.voice_log(call, "Набор номера")


def locate(s, correlation_id):
    for camp in s["campaigns"]:
        if camp.get("mode") != "phone":
            continue
        for call in camp["calls"]:
            if call.get("correlation_id") == correlation_id or any(
                a.get("correlation_id") == correlation_id for a in call.get("attempt_history", [])
            ):
                return camp, call
    return None


def bootstrap(s, correlation_id):
    found = locate(s, correlation_id)
    if not found:
        raise ValueError("Вызов не найден")
    camp, call = found
    if (call.get("correlation_id") != correlation_id or camp["status"] != "running"
            or call.get("dispatch") not in ("sending", "submitted", "uncertain")):
        raise ValueError("Вызов неактивен")
    return {"message": camp["message"], "phrase": camp["phrase"], "name": call["worker"]["name"], "phone": call["worker"]["phone"]}


def event(s, body):
    eid = body.get("event_id")
    correlation_id = body.get("correlation_id")
    kind = body.get("type")
    if not isinstance(eid, str) or len(eid) > 128 or not isinstance(correlation_id, str) or kind not in ("connected", "assistant", "worker", "ended"):
        raise ValueError("Некорректное событие")
    found = locate(s, correlation_id)
    if not found:
        raise ValueError("Вызов не найден")
    camp, call = found
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    seen = camp.setdefault("seen_events", {})
    if eid in seen:
        if seen[eid] != digest:
            raise ValueError("Конфликт события")
        return False
    if call.get("correlation_id") != correlation_id:
        raise ValueError("Вызов уже завершён")
    if camp["status"] != "running" or call is not camp["calls"][camp["current_index"]]:
        raise ValueError("Вызов уже завершён")
    text = body.get("text", "")
    limit = 5000 if kind == "assistant" else 2000
    if kind in ("assistant", "worker") and (not isinstance(text, str) or not text.strip() or len(text) > limit):
        raise ValueError("Некорректная реплика")
    if kind in ("assistant", "worker") and not call.get("connected"):
        raise ValueError("Нет соединения")
    seen[eid] = digest
    if kind == "connected":
        call["connected"] = True
        c.voice_log(call, "Соединение")
    elif kind == "assistant":
        c.voice_log(call, "Реплика диспетчера", "Диспетчер", text)
    elif kind == "worker":
        label = classify_for_worker(text, call["worker"]["name"], camp["phrase"])
        corrected = canonical_confirmation(text, call["worker"]["name"], camp["phrase"]) if label == "yes" else None
        c.voice_log(call, "Получен ответ", "Работник", corrected or text, label)
        if corrected and corrected != text:
            call["events"][-1]["raw_text"] = text
        if label in ("yes", "no") and not call.get("result"):
            call["color"], call["result"] = outcome(label)
            call["reason"] = c.REASONS[label]
        elif not call.get("result"):
            attempts = sum(1 for e in call["events"] if e.get("speaker") == "Работник" and e.get("text"))
            if attempts >= 3:
                call.update(color="yellow", result="unconfirmed", reason="confirmation_attempts_exhausted")
    else:
        reason = body.get("reason", "")
        if not call.get("result"):
            if call.get("connected"):
                call.update(color="yellow", result="unconfirmed", reason=body.get("reason", "disconnected_after_connection"))
            else:
                call.update(color="red", result="not_connected", reason=body.get("reason", "connection_failed"))
        c.voice_log(call, "Завершено")
        # A model outage affects the whole campaign. Do not dial again or
        # misclassify the remaining recipients as unreachable.
        if reason in ("model_quota_exhausted", "model_disconnected", "model_error"):
            camp.update(status="stopped", stop_after_current=True)
            for other in camp["calls"]:
                if other is not call and not other.get("result"):
                    other.update(stage="Остановлено", result="stopped", reason=reason, color="gray")
            return True
        # Retry only after the provider has definitively ended this call.
        # Explicit refusals and provider configuration errors are terminal.
        if (not camp.get("stop_after_current")
                and call.get("result") in ("unconfirmed", "not_connected")
                and call.get("reason") not in ("provider_failed_403", "transcription_unavailable")
                and call.get("dial_count", 1) < camp.get("dial_attempts", 1)):
            previous = {k: call[k] for k in (
                "correlation_id", "events", "result", "reason", "color", "connected", "provider_id"
            ) if k in call}
            call.setdefault("attempt_history", []).append(previous)
            call.update(events=[], result=None, color="gray", stage="Ожидание повторного дозвона",
                        dispatch="pending", correlation_id=c.uid())
            for field in ("connected", "reason", "provider_id"):
                call.pop(field, None)
            return True
        camp["current_index"] += 1
        if camp.get("stop_after_current"):
            camp["status"] = "stopped"
        elif camp["current_index"] >= len(camp["calls"]):
            camp["status"] = "completed"
    return True
