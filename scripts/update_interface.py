from pathlib import Path
def edit(p,f):
 p=Path(p);s=p.read_text(encoding='utf-8-sig');p.write_text(f(s),encoding='utf-8')
def html(s):
 s=s.replace('</textarea>','''</textarea>
<div class="confirmation">Для подтверждения назовите свою фамилию и скажите <input id="phrase" aria-label="Фраза подтверждения" maxlength="80" value="Да, я буду"> <span class="muted">Фраза подбирается по тексту сообщения. Её можно изменить.</span></div>''')
 s=s.replace('<div class="hint" id="voiceHint"','<label class="recordOption"><input type="checkbox" id="recordClip"> Сохранить аудиофрагмент ответа в этом браузере</label>\n<div class="hint" id="voiceHint"')
 return s
edit('public/index.html',html)
def ui(s):
 s=s.replace('op==="start"?crypto.randomUUID():null','(op==="start"||op==="voice_start")?crypto.randomUUID():null')
 s=s.replace('ids:state.workers.map(w=>w.id)','ids:state.workers.map(w=>w.id),phrase:getPhrase()')
 s=s.replace('ids:[...selected]','ids:[...selected],phrase:getPhrase()')
 s=s.replace(' $("historyList").replaceChildren();',' renderExtras(c,calls,current);\n $("historyList").replaceChildren();')
 s=s.replace('if(op==="start"){viewed=null;focus=null}','if(op==="start"||op==="voice_start"){viewed=null;focus=null}')
 return s
edit('public/ui.js',ui)
def css(s):
 return s+'''
.confirmation{color:#627487;background:#f0f3f6;border:1px solid #d7e0e8;border-top:0;border-radius:0 0 9px 9px;padding:12px 14px;line-height:1.6}
.confirmation input{display:inline-block;width:190px;margin:0 4px;padding:5px 8px;background:#fff;color:#465c70}
.confirmation .muted{display:block}
.messagePanel textarea{min-height:105px;margin-bottom:0;border-radius:9px 9px 0 0}
.messagePanel{margin-bottom:18px}.actions{display:flex;flex-wrap:wrap;align-items:center;gap:9px;margin-top:12px}
.actions .primary{width:auto;margin:4px 0;padding:11px 18px}
.timelineItem{border-left:2px solid #c8dcd9;padding:8px 10px;margin-left:5px}
.timelineItem small{letter-spacing:0;color:#65798a}
[hidden]{display:none!important}
#stage{font-weight:700;color:#087f76;margin-bottom:12px}
#voiceControls{margin-top:12px}
.recordOption{display:flex;align-items:center;gap:8px;color:#52677a;font-size:13px}
.recordOption input{width:auto}
.resultCard{padding:12px 0;border-top:1px solid #dce5ed;overflow-wrap:anywhere}
.resultCard summary{cursor:pointer;color:#087f76;font-size:13px}
.resultCard audio{width:100%;margin-top:8px}
.resultCard .quote{background:#edf5f3;padding:8px;border-radius:7px;margin:8px 0}
'''
edit('public/ui.css',css)

