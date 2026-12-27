"""Private streaming Vosk service. Audio is processed in memory."""
import os, time, json, threading
from fastapi import FastAPI, Request, HTTPException
from vosk import Model, KaldiRecognizer, SetLogLevel
app=FastAPI(title="Local speech",version="1.0.0")
SetLogLevel(-1)
model=None
sessions={}
lock=threading.Lock()
def load():
    global model
    if model is None:
        model=Model(os.getenv("VOSK_MODEL","/models/vosk-model-small-ru-0.22"))
    return model
@app.on_event("startup")
def startup(): load()
@app.get("/healthz")
def health():return {"status":"live"}
@app.get("/readyz")
def ready():
    if model is None:raise HTTPException(503)
    return {"status":"ready"}
@app.post("/api/v1/recognize/{session_id}")
async def recognize(session_id:str,req:Request,final:bool=False):
    import re
    if not re.fullmatch(r"[a-f0-9-]{36}",session_id):raise HTTPException(400)
    data=await req.body()
    if len(data)>65536 or len(data)%2:raise HTTPException(400)
    with lock:
        now=time.monotonic()
        for k in list(sessions):
            if now-sessions[k][1]>90:del sessions[k]
        if session_id not in sessions:
            if len(sessions)>=32:raise HTTPException(503)
            sessions[session_id]=(KaldiRecognizer(load(),16000),now,[])
        rec,_,parts=sessions[session_id]
        if data and rec.AcceptWaveform(data):
            txt=json.loads(rec.Result()).get("text","")
            if txt:parts.append(txt)
        if final:
            txt=json.loads(rec.FinalResult()).get("text","")
            if txt:parts.append(txt)
            del sessions[session_id]
            return {"final":True,"text":" ".join(parts)}
        sessions[session_id]=(rec,now,parts)
        partial=json.loads(rec.PartialResult()).get("partial","")
        return {"final":False,"text":" ".join(parts+[partial]).strip(),"segments":len(parts)}

