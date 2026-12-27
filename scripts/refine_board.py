from pathlib import Path
p=Path('public/ui.js');s=p.read_text(encoding='utf-8-sig')
s=s.replace('selected=new Set(),viewed=null','selected=new Set(),knownWorkers=new Set(),viewed=null')
s=s.replace('function render(){\n let c=', '''function render(){
 for(const w of state.workers)if(!knownWorkers.has(w.id)){knownWorkers.add(w.id);selected.add(w.id)}
 let c=''')
s=s.replace('check.type="checkbox";check.checked=selected.has(w.id);','check.type="checkbox";check.setAttribute("aria-label","Звонить: "+w.name);check.checked=selected.has(w.id);')
s=s.replace('$("start").onclick=()=>startVoice(state.workers.map(w=>w.id));','$("start").onclick=()=>startVoice(state.workers.filter(w=>selected.has(w.id)).map(w=>w.id));')
p.write_text(s,encoding='utf8')
p=Path('public/index.html');s=p.read_text(encoding='utf-8-sig').replace('☎ Обзвонить всех','☎ Обзвонить отмеченных');p.write_text(s,encoding='utf8')
p=Path('public/voice.js');s=p.read_text(encoding='utf-8-sig')
s=s.replace('u.onend=()=>','u.onstart=()=>{clearTimeout(v.speechTimer);v.speechTimer=setTimeout(()=>{if(voiceRun===v&&!v.listening){speechSynthesis.cancel();listen()}},Math.max(30000,text.length*180))};\n u.onend=()=>')
p.write_text(s,encoding='utf8')

