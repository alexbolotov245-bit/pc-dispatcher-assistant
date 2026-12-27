import os, time, hmac, hashlib, secrets
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response
from pathlib import Path
from pydantic import BaseModel, Field
from services.commands import Action
from services.orchestration_client import orchestration_request
from services.tracing import install_trace
from services.voice_lab import lab_enabled, lab_config, create_session

app = FastAPI(title="Помощник диспетчера ПЧ", version="1.0.0")
from services.hosted_gateway import router as hosted_gateway
app.include_router(hosted_gateway)
from services.store import StorageConflict

@app.exception_handler(StorageConflict)
async def storage_conflict(req, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409)
install_trace(app)
ROOT = Path(__file__).parent
PASSWORD = os.getenv("OPERATOR_PASSWORD", "")
SECRET = os.getenv("SESSION_SECRET", "")
PROD = bool(os.getenv("VERCEL"))

def token(exp):
    return hmac.new(SECRET.encode(), str(exp).encode(), hashlib.sha256).hexdigest()

def authorized(req):
    if not PROD and not PASSWORD and not SECRET:
        return True
    if not PASSWORD or len(SECRET)<32:
        return False
    try:
        exp, sig = req.cookies.get("dispatcher_session","").split(".")
        return int(exp)>time.time() and hmac.compare_digest(sig, token(exp))
    except (ValueError, TypeError):
        return False

def guard(req):
    if not authorized(req):
        raise HTTPException(401, "Войдите в систему")
    # Browser mutations must originate from this host.
    origin = req.headers.get("origin")
    if req.method != "GET" and origin:
        from urllib.parse import urlparse
        if urlparse(origin).netloc != req.headers.get("host"):
            raise HTTPException(403, "Недопустимый источник")

@app.get("/")
def home():
    return FileResponse(ROOT/"public"/"index.html")

@app.get("/rail-designs")
def rail_designs():
    return FileResponse(ROOT/"public"/"rail-designs.html")

@app.get("/voice-lab")
def voice_lab(req: Request):
    if not lab_enabled():
        raise HTTPException(404, "Голосовой стенд выключен")
    guard(req)
    return FileResponse(ROOT/"public"/"voice-lab.html")

@app.get("/voice-lab.js")
def voice_lab_js():
    return FileResponse(ROOT/"public"/"voice-lab.js", media_type="text/javascript")

@app.get("/api/v1/voice-lab/config")
def voice_lab_config(req: Request):
    guard(req)
    return lab_config()

@app.post("/api/v1/voice-lab/session")
async def voice_lab_session(req: Request):
    guard(req)
    if req.headers.get("x-voice-consent") != "yes":
        raise HTTPException(400, "Подтвердите передачу аудио провайдеру")
    raw = await req.body()
    if len(raw) > 32768:
        raise HTTPException(413, "Слишком большой запрос")
    try:
        sdp = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(400, "Некорректное описание WebRTC")
    import asyncio
    voice = req.headers.get("x-voice-choice", "cedar")
    answer = await asyncio.to_thread(create_session, sdp, voice)
    return Response(answer, media_type="application/sdp", headers={"Cache-Control":"no-store", "X-Selected-Voice":voice})


class DispatcherVoiceSession(BaseModel):
    sdp: str = Field(max_length=32768)
    campaign_id: str = Field(max_length=80)
    worker_id: str = Field(max_length=80)


@app.post("/api/v1/dispatcher-voice/session")
async def dispatcher_voice_session(req: Request, body: DispatcherVoiceSession):
    guard(req)
    if not lab_enabled():
        raise HTTPException(503, "Голосовая модель не включена")
    if req.headers.get("x-voice-consent") != "yes":
        raise HTTPException(400, "Подтвердите передачу звука провайдеру")
    data = orchestration_request("state")
    camp = next((x for x in data["campaigns"] if x["id"] == body.campaign_id and x["status"] == "running" and x.get("mode") == "voice"), None)
    if not camp:
        raise HTTPException(409, "Обзвон уже не идёт")
    call = camp["calls"][camp["current_index"]]
    if call["worker"]["id"] != body.worker_id or call.get("dial_due") or not any(e["stage"].startswith("Соединение") for e in call["events"]):
        raise HTTPException(409, "Получатель не готов к разговору")
    name = call["worker"]["name"]
    instruction = (
        "Ты ИИ-помощник диспетчера. Это учебный разговор, телефонных звонков нет. "
        "Говори по-русски кратко, естественно и вежливо. "
        "Сообщение диспетчера: " + camp["message"] + " "
        "Работник: " + name + ". Фраза подтверждения: " + camp["phrase"] + ". "
        "Сразу представься, один раз произнеси сообщение и попроси назвать фамилию и фразу подтверждения либо прямо отказаться. "
        "Твоя цель: получить фамилию вместе с указанной фразой или явный отказ. "
        "На вопросы отвечай не более чем одним коротким предложением по известным фактам. "
        "Если подробностей нет, направь к руководителю и вернись к подтверждению. "
        "На посторонние темы не переходи, подробности и обещания не выдумывай. "
        "Не более трёх просьб о подтверждении. При отказе не уговаривай. "
        "После трёх безрезультатных ответов скажи, что подтверждение не получено и диспетчер будет уведомлён. "
        "После ясного подтверждения коротко поблагодари."
    )
    import asyncio
    answer = await asyncio.to_thread(create_session, body.sdp, "cedar", instruction)
    return Response(answer, media_type="application/sdp", headers={"Cache-Control":"no-store"})

@app.get("/ui.js")
def js():
    return FileResponse(ROOT/"public"/"ui.js", media_type="text/javascript")

@app.get("/ui.css")
def css():
    return FileResponse(ROOT/"public"/"ui.css", media_type="text/css")

@app.get("/healthz")
def health():
    return {"status":"live"}

@app.get("/readyz")
def ready():
    embedded = os.getenv("DISPATCHER_EMBEDDED") == "1"
    if PROD and (not (os.getenv("ORCHESTRATOR_URL") or embedded) or not PASSWORD or len(SECRET)<32):
        raise HTTPException(503,"Configuration required")
    try:
        url = os.getenv("ORCHESTRATOR_URL", "").rstrip("/")
        if embedded:
            from services.store import transaction
            if not all(os.getenv(k) for k in ("SUPABASE_URL", "SUPABASE_ANON_KEY", "DISPATCHER_STORAGE_SECRET")):
                raise RuntimeError("Storage not configured")
            with transaction():
                pass
        elif url:
            import urllib.request
            with urllib.request.urlopen(url + "/readyz", timeout=5):
                pass
        else:
            from services.store import transaction
            with transaction():
                pass
    except Exception:
        raise HTTPException(503,"Storage unavailable")
    return {"status":"ready"}

@app.post("/api/v1/login")
async def login(req: Request):
    origin = req.headers.get("origin")
    if origin:
        from urllib.parse import urlparse
        if urlparse(origin).netloc != req.headers.get("host"):
            raise HTTPException(403)
    body = await req.json()
    if not PASSWORD or len(SECRET)<32 or not hmac.compare_digest(str(body.get("password","")), PASSWORD):
        raise HTTPException(401,"Неверный пароль")
    exp = int(time.time())+28800
    response = JSONResponse({"ok":True})
    response.set_cookie("dispatcher_session",f"{exp}.{token(exp)}",httponly=True,secure=PROD,samesite="strict",max_age=28800)
    return response

@app.post("/api/v1/logout")
def logout(req: Request):
    guard(req)
    response = JSONResponse({"ok":True})
    response.delete_cookie("dispatcher_session")
    return response

@app.get("/api/v1/state")
def state(req: Request):
    guard(req)
    return orchestration_request("state")


@app.post("/api/v1/action")
def action(req: Request, body: Action):
    guard(req)
    if (PROD or os.getenv("ENABLE_REAL_CALLS")=="1") and body.op in ("start", "voice_start", "voice_retry", "resume_voice"):
        raise HTTPException(400, "Используйте телефонный обзвон")
    if body.op == "phone_confirm" and (not PASSWORD or len(SECRET) < 32):
        raise HTTPException(503, "Для реальных звонков настройте вход оператора")
    result = orchestration_request("action", body.model_dump(exclude_none=True), req.headers.get("Idempotency-Key"))
    if body.op == "phone_confirm" and os.getenv("DISPATCHER_EMBEDDED") == "1":
        from services.hosted_dispatch import dispatch_once
        dispatch_once()
    return result


# Hosted preview uses an isolated browser simulation until production is configured.
@app.get("/api/v1/config")
def config():
    return {"phoneOnly": PROD or os.getenv("ENABLE_REAL_CALLS")=="1", "browserDemo": PROD and not bool(os.getenv("ORCHESTRATOR_URL") or os.getenv("DISPATCHER_EMBEDDED")=="1"), "localSpeech": not PROD and bool(os.getenv("SPEECH_URL")),
            "voiceLab": lab_enabled(), "realtimeVoice": lab_enabled() and bool(os.getenv("OPENAI_API_KEY")),
            "telephonyEnabled": os.getenv("ENABLE_REAL_CALLS")=="1" and bool(os.getenv("ORCHESTRATOR_URL") or os.getenv("DISPATCHER_EMBEDDED")=="1")}


@app.get("/demo.js")
def demo_js():
    return FileResponse(ROOT/"public"/"demo.js", media_type="text/javascript")



@app.get("/lesson-lite.docx")
def lesson():
    return FileResponse(ROOT/"public"/"lesson-lite.docx",filename="lesson-lite.docx")


@app.get("/lesson-lite.pdf")
def lesson_pdf():
    return FileResponse(ROOT/"public"/"lesson-lite.pdf",media_type="application/pdf")


@app.get("/dispatcher-report.docx")
def dispatcher_report_docx():
    return FileResponse(ROOT/"public"/"dispatcher-report.docx",filename="dispatcher-report.docx")


@app.get("/dispatcher-report.pdf")
def dispatcher_report_pdf():
    return FileResponse(ROOT/"public"/"dispatcher-report.pdf",media_type="application/pdf")



@app.get("/voice.js")
def voice_js():
    return FileResponse(ROOT/"public"/"voice.js",media_type="text/javascript")

@app.get("/local-speech.js")
def local_speech_js():
    return FileResponse(ROOT/"public"/"local-speech.js",media_type="text/javascript")

@app.get("/realtime-dispatch.js")
def realtime_dispatch_js():
    return FileResponse(ROOT/"public"/"realtime-dispatch.js", media_type="text/javascript")

@app.post("/api/v1/recognize/{session_id}")
async def recognize_proxy(session_id:str,req:Request,final:bool=False):
    guard(req)
    import re, asyncio, urllib.request, urllib.error, json
    if PROD or not os.getenv("SPEECH_URL"): raise HTTPException(503,"Локальное распознавание недоступно")
    if not re.fullmatch(r"[a-f0-9-]{36}",session_id): raise HTTPException(400)
    data=await req.body()
    if len(data)>65536 or len(data)%2: raise HTTPException(400)
    url=os.environ["SPEECH_URL"].rstrip("/")+"/api/v1/recognize/"+session_id+"?final="+str(final).lower()
    def forward():
        request=urllib.request.Request(url,data=data,method="POST",headers={"Content-Type":"application/octet-stream"})
        with urllib.request.urlopen(request,timeout=15) as response:
            return json.load(response)
    try:return await asyncio.to_thread(forward)
    except (OSError,ValueError):raise HTTPException(503,"Сервис распознавания недоступен")
