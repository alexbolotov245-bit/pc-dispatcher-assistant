"""Versioned dialogue boundary. Local policy is available for isolated tests."""
import json
import os
import urllib.error
import urllib.request
from services.tracing import correlation_id

SCENARIOS = ["yes", "no", "repeat", "unclear", "silence", "unconnected", "delayed_connection", "disconnect"]


class DialogueUnavailable(RuntimeError):
    pass


def _call(operation, payload):
    if os.getenv("DISPATCHER_EMBEDDED") == "1":
        from services import dialogue
        return getattr(dialogue, operation)(**payload)
    url = os.getenv("DIALOGUE_URL", "").rstrip("/")
    if not url:
        if os.getenv("ORCHESTRATOR_TOKEN"):
            raise DialogueUnavailable("Адрес сервиса диалога не настроен")
        from services import dialogue
        return getattr(dialogue, operation)(**payload)
    req = urllib.request.Request(
        url + "/api/v1/" + operation.replace("_", "-"),
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json", "X-Request-ID": correlation_id()},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as response:
            return json.load(response)["value"]
    except (OSError, ValueError, KeyError) as exc:
        raise DialogueUnavailable("Сервис диалога недоступен") from exc


def confirmation_prompt(phrase):
    return _call("confirmation_prompt", dict(phrase=phrase))


def clarification_reply(text, phrase, message=""):
    return _call("clarification_reply", dict(text=text, phrase=phrase, message=message))


def classify_for_worker(text, name, phrase):
    return _call("classify_for_worker", dict(text=text, name=name, phrase=phrase))


def outcome(answer):
    return tuple(_call("outcome", dict(answer=answer)))


def script(message, scenario, phrase="Да, я буду", name="Работник"):
    return _call("script", dict(message=message, scenario=scenario, phrase=phrase, name=name))
