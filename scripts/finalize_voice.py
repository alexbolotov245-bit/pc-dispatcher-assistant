from pathlib import Path
def edit(p,f):
 p=Path(p);s=p.read_text(encoding='utf-8-sig');p.write_text(f(s),encoding='utf8')
def demo(s):
 s=s.replace('let ds=JSON.parse(sessionStorage.getItem("dispatcher-demo-v1")','let ds=JSON.parse(localStorage.getItem("dispatcher-demo-v1")||sessionStorage.getItem("dispatcher-demo-v1")')
 s=s.replace('sessionStorage.setItem("dispatcher-demo-v1"','localStorage.setItem("dispatcher-demo-v1"')
 return s
edit('public/demo.js',demo)
def ui(s):
 s=s.replace('Список хранится в этой вкладке.','Данные сохраняются в этом браузере.')
 s=s.replace('state=await api("action",{op,...extra},(op==="start"||op==="voice_start")?crypto.randomUUID():null);','state=await api("action",{op,...extra},(op==="start"||op==="voice_start")?crypto.randomUUID():null);if(op==="clear")await clipStore("clear").catch(()=>{});')
 return s
edit('public/ui.js',ui)
def voice(s):
 s=s.replace('$("clear").addEventListener("click",()=>{if(!state.campaigns.some(x=>x.status==="running"))clipStore("clear").catch(()=>{})});','')
 return s
edit('public/voice.js',voice)
def html(s):
 return s.replace('id="voiceHint" hidden','id="voiceHint"')
edit('public/index.html',html)
def camp(s):
 return s.replace('                stop(s,c["id"])','                voice_timeout(s,c["id"])')
edit('services/campaign.py',camp)

