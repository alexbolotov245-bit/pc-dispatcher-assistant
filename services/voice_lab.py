"""Isolated WebRTC voice experiment. No calls or recordings are created."""
import json
import os
import secrets
import urllib.error
import urllib.request
from fastapi import HTTPException


def lab_enabled():
    return os.getenv("VOICE_LAB_ENABLED") == "1"


def lab_config():
    return {
        "enabled": lab_enabled(),
        "configured": bool(os.getenv("OPENAI_API_KEY")),
        "model": os.getenv("REALTIME_MODEL", "gpt-realtime-2.1"),
    }


VOICES = ("cedar", "marin", "sage", "shimmer", "coral")


def session_config(voice="cedar", instructions=None):
    if voice not in VOICES:
        raise HTTPException(400, "Неизвестный голос")
    return {
        "type": "realtime",
        "model": lab_config()["model"],
        "instructions": instructions or (
            "Ты учебный голосовой помощник диспетчера. Говори только по-русски "
            "с естественным русским произношением, без англоязычного акцента. "
            "Произноси слова ровно и ясно, не подражай иностранной манере речи. "
            "Это учебный разговор для проверки голоса и перебивания. Звонков и действий не выполняй. "
            "Сообщение диспетчера: сегодня в 15:00 плановый инструктаж, подойдите в диспетчерскую. "
            "Цель разговора: получить фамилию и явное согласие со словами «Да, я буду» либо явный отказ. "
            "Сразу после начала представься ИИ-помощником, один раз сообщи тему и попроси назвать фамилию "
            "и сказать «Да, я буду» или прямо отказаться. Дай человеку возможность перебить тебя. "
            "На вопрос по теме отвечай одним коротким предложением, если ответ известен из сообщения. "
            "Если подробностей нет, направь к руководителю. Затем снова попроси нужный ответ. "
            "На посторонние темы не переходи, на провокации не реагируй. Отвечай не длиннее двух коротких предложений. "
            "Не повторяй всё сообщение без просьбы. Проси подтверждение не более трёх раз за разговор. "
            "Если получены фамилия и ясное согласие, коротко поблагодари и закончи тему. "
            "Если человек явно отказался, прими отказ без уговоров. "
            "Если после третьего запроса ответа нет, скажи, что подтверждение не получено и диспетчер будет уведомлён. "
            "Не утверждай, что результат сохранён в базе: этот стенд ничего не записывает."
        ),
        "audio": {
            "input": {
                "turn_detection": {
                    "type": "server_vad",
                    "interrupt_response": True,
                    "create_response": True,
                },
                "transcription": {"model": "gpt-4o-mini-transcribe"},
            },
            "output": {"voice": voice},
        },
    }


def create_session(sdp, voice="cedar", instructions=None):
    if not lab_enabled():
        raise HTTPException(404, "Голосовой стенд выключен")
    key = os.getenv("OPENAI_API_KEY", "")
    if not key:
        raise HTTPException(503, "На сервере не настроен ключ OpenAI")
    if not sdp.startswith("v=0") or len(sdp.encode()) > 32768:
        raise HTTPException(400, "Некорректное описание WebRTC")
    boundary = "voice-lab-" + secrets.token_hex(16)
    parts = []
    for name, value in (("sdp", sdp), ("session", json.dumps(session_config(voice, instructions), ensure_ascii=False))):
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n'
            + value + "\r\n"
        )
    payload = ("".join(parts) + f"--{boundary}--\r\n").encode()
    req = urllib.request.Request(
        "https://api.openai.com/v1/realtime/calls", data=payload, method="POST",
        headers={"Authorization": "Bearer " + key,
                 "Content-Type": "multipart/form-data; boundary=" + boundary},
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as response:
            answer = response.read(65537)
            if len(answer) > 65536:
                raise ValueError("SDP too large")
            return answer
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise HTTPException(503, "OpenAI отклонил доступ к голосовой модели") from exc
        if exc.code == 429:
            raise HTTPException(503, "Достигнут лимит OpenAI") from exc
        raise HTTPException(502, "OpenAI не создал голосовую сессию") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(502, "Не удалось связаться с голосовым сервисом") from exc
