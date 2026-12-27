from pathlib import Path
def edit(p,f):
 p=Path(p);s=p.read_text(encoding='utf-8-sig');p.write_text(f(s),encoding='utf8')
def app(s):
 s=s.replace('return {"browserDemo": PROD and not bool(os.getenv("DATABASE_URL"))}','return {"browserDemo": PROD and not bool(os.getenv("DATABASE_URL")), "localSpeech": not PROD and bool(os.getenv("SPEECH_URL"))}')
 return s+'''
@app.get("/local-speech.js")
def local_speech_js():
    return FileResponse(ROOT/"public"/"local-speech.js",media_type="text/javascript")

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
'''
edit('app.py',app)
def ui(s):
 return s.replace('let state={workers:[]','let localSpeech=false;let state={workers:[]').replace('localDemo=cfg.browserDemo;','localDemo=cfg.browserDemo;localSpeech=cfg.localSpeech;').replace('card.append(dot(x.color),el("b",results[x.result]||"Ожидание результата"));','let head=el("div");head.append(dot(x.color),el("b",x.worker.name+" · "+(results[x.result]||"Ожидание результата")));card.append(head);')
edit('public/ui.js',ui)
def voice(s):
 s=s.replace('v.cancelled=true;clearTimeout(v.timer);','v.cancelled=true;stopLocalRecognition(v);clearTimeout(v.timer);')
 s=s.replace('v.busy=true;clearTimeout(v.timer);','v.busy=true;stopLocalRecognition(v);clearTimeout(v.timer);')
 s=s.replace('  v.clipDone=null;','  v.clipDone=null;v.stream?.getTracks().forEach(t=>t.stop());v.stream=null;')
 s=s.replace(' const SR=window.SpeechRecognition',' if(localSpeech){await startLocalRecognition(v);return}\n const SR=window.SpeechRecognition')
 s=s.replace('},60000);','},15000);')
 return s
edit('public/voice.js',voice)
def html(s):
 return s.replace('Распознавание браузера может передавать звук его поставщику. Аудиозапись включается отдельно.','Локальный Docker использует Vosk для распознавания. В веб-версии распознавание может передавать звук поставщику браузера. Аудиозапись включается отдельно.').replace('<script src="/voice.js"></script>','<script src="/voice.js"></script><script src="/local-speech.js"></script>')
edit('public/index.html',html)

