let voiceRun=null,phraseEdited=false,clipDbPromise;
function getPhrase(){return ($("phrase").value.trim()||"Да, я буду").replace(/[.!?]+$/,"")}
$("message").addEventListener("input",()=>{if(!phraseEdited)$("phrase").value=/выш(ли|ел|ла)|на смен|выход на/i.test($("message").value)?"Да, я вышел":"Да, я буду"});
$("phrase").addEventListener("input",()=>phraseEdited=true);
function promptFor(p){return "Для подтверждения назовите свою фамилию и скажите: "+p+"."}
function voiceWords(s){return s.toLowerCase().replace(/ё/g,"е").match(/[а-яa-z]+/g)||[]}
function classifyVoice(text,name,phrase){
 let t=voiceWords(text),n=voiceWords(name),p=voiceWords(phrase),flat=" "+t.join(" ")+" ";
 if(["прошу повторить","повторите","повторите пожалуйста"].includes(t.join(" ")))return "repeat";
 if(["нет","не понял","не поняла"].includes(t.join(" ")))return "no";
 if(/(?:^| )не (?:буду|пойду|вышел|вышла|приеду|приду)(?: |$)/.test(t.join(" "))&&!t.some(w=>w==="да"||w==="но"||w==="нет"))return "no";
 if(n.length&&p.length&&n.every(w=>t.includes(w))&&!t.some(w=>w==="нет"||w==="не")&&flat.includes(" "+p.join(" ")+" "))return "yes";
 return "unclear";
}
function dbClips(){
 if(!clipDbPromise)clipDbPromise=new Promise((resolve,reject)=>{
  let r=indexedDB.open("dispatcher-voice-clips",1);
  r.onupgradeneeded=()=>r.result.createObjectStore("clips");
  r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error);
 });return clipDbPromise;
}
async function clipStore(op,key,blob){
 let db=await dbClips();return new Promise((resolve,reject)=>{
  let tx=db.transaction("clips",op==="get"?"readonly":"readwrite"),st=tx.objectStore("clips");
  let r=op==="get"?st.get(key):op==="put"?st.put(blob,key):st.clear();
  tx.oncomplete=()=>resolve(r.result);tx.onerror=()=>reject(tx.error);
 });
}
function stopMedia(){
 let v=voiceRun;if(!v)return;
 if(v.realtime)closeRealtimeCall(v);
 v.cancelled=true;stopBargeMonitor(v);stopLocalRecognition(v);clearTimeout(v.timer);clearTimeout(v.speechTimer);
 try{v.rec?.abort()}catch{}
 if("speechSynthesis" in window)speechSynthesis.cancel();
 if(v.recorder?.state==="recording")v.recorder.stop();
 v.stream?.getTracks().forEach(t=>t.stop());
 voiceRun=null;$("voiceControls").hidden=true;$("cancelCall").hidden=true;$("audioStatus").textContent="";
 $("interrupt").hidden=false;$("listenAgain").hidden=false;$("dispatcherAudio").hidden=true;
 if(typeof render==="function")render();
}
function activeCall(c){return c?.calls[c.current_index||0]}
function showCurrent(c){
 let x=activeCall(c);if(!x)return;
 $("stage").textContent=x.worker.name+" · "+x.stage;
 $("transcript").replaceChildren();
 for(const e of x.events||[])if(e.text){
  let b=el("div",null,"bubble "+(e.speaker==="Работник"?"worker":""));
  b.append(el("small",e.speaker),el("div",e.text));$("transcript").append(b)
 }
}
async function startVoice(ids,smart=false){
 if(!smart&&!ids.length){err("Отметьте хотя бы одного получателя в столбце «Звонить».");return}
 try{
  err("");stopMedia();
  let message=$("message").value.trim();
  if(!message&&!phoneOnly&&!$("phoneMode").checked)message=liveCampaigns()[0]?.message||"";
  if(!smart&&!message)throw Error("Введите сообщение для текущего обзвона.");
  if(phoneOnly&&!phoneAvailable)throw Error("Телефония не настроена");
  if(phoneOnly||$("phoneMode").checked){
   if(smart)throw Error("Повторный телефонный обзвон требует отдельного просмотра получателей");
   let reviewed=await api("action",{op:"phone_prepare",message,ids,phrase:getPhrase(),dial_attempts:dialAttempts()},crypto.randomUUID());
   let review=reviewed.phone_review;
   let list=review.workers.map(w=>w.name+" · "+w.phone).join("\n");
   if(!confirm("РЕАЛЬНЫЕ ТЕЛЕФОННЫЕ ЗВОНКИ через Voximplant\n\nСообщение: "+review.message+"\nФраза подтверждения: "+review.phrase+"\nМаксимум попыток на получателя: "+review.dial_attempts+"\n\nПолучатели:\n"+list+"\n\nПодтвердить платный запуск?"))return;
   state=await api("action",{op:"phone_confirm",review_id:review.id},crypto.randomUUID());
   viewed=null;lastBoard="";render();return;
  }
  let body=smart?{op:"voice_retry",dial_attempts:dialAttempts()}:{op:"voice_start",message,ids,phrase:getPhrase(),dial_attempts:dialAttempts()};
  state=await api("action",body,crypto.randomUUID());
  viewed=null;lastBoard="";let c=state.campaigns[0];attachVoice(c);
 }catch(e){err(e.message)}
}
function attachVoice(c){
 let x=activeCall(c);if(!x)return;
 const useRealtime=realtimeVoice&&$("realtimeConsent").checked;
 voiceRun={cid:c.id,wid:x.worker.id,busy:false,realtime:useRealtime};$("voiceControls").hidden=false;$("cancelCall").hidden=false;
 $("interrupt").hidden=useRealtime;$("listenAgain").hidden=useRealtime;$("dispatcherAudio").hidden=!useRealtime;
 render();showCurrent(c);
 driveVoice(c,voiceRun);
}
function driveVoice(c,v){
 let x=activeCall(c);if(!x)return;
 v.wid=x.worker.id;v.listening=false;v.busy=false;v.dialing=!!x.dial_due;
 showCurrent(c);
 if(v.dialing){$("stage").textContent=x.worker.name+" · Дозвон, попытка "+x.dial_count;return}
 if(v.realtime){startRealtimeCall(c,v);return}
 speakAndListen([...x.events].reverse().find(e=>e.speaker==="Диспетчер")?.text||c.message);
}
function syncVoice(){
 let v=voiceRun;if(!v||v.busy)return;
 let c=state.campaigns.find(x=>x.id===v.cid);
 if(!c||c.status!=="running"){if(v.dialing)stopMedia();return}
 let x=activeCall(c);
 if(x&&(x.worker.id!==v.wid||v.dialing&&!x.dial_due))driveVoice(c,v);
}
function makeUtterance(text){
 let u=new SpeechSynthesisUtterance(text);u.lang="ru-RU";
 let voices=speechSynthesis.getVoices().filter(x=>x.lang.toLowerCase().startsWith("ru"));
 u.voice=voices.find(x=>/neural|natural|натуральн/i.test(x.name))||voices[0]||null;
 return u;
}
function speakClosing(text,v){
 if(!("speechSynthesis" in window))return Promise.resolve();
 return new Promise(resolve=>{
  let done=false,u=makeUtterance(text),timer=setTimeout(finish,15000);
  function finish(){if(done)return;done=true;clearTimeout(timer);resolve()}
  u.onend=finish;u.onerror=finish;
  speechSynthesis.cancel();speechSynthesis.speak(u);
 });
}
async function processResponse(text,timeout=false,cancel=false){
 let v=voiceRun;if(!v||v.busy||(!timeout&&!cancel&&!text.trim()))return;
 if(v.realtime){await realtimeUserAnswer(v,text,timeout,cancel);return}
 v.busy=true;stopBargeMonitor(v);stopLocalRecognition(v);clearTimeout(v.timer);clearTimeout(v.speechTimer);
 if(cancel&&"speechSynthesis" in window)speechSynthesis.cancel();
 try{v.rec?.abort()}catch{}
 if(v.recorder?.state==="recording")v.recorder.stop();
 try{
  if(!timeout&&!cancel&&v.clipDone){let blob=await v.clipDone;if(blob?.size)await clipStore("put",v.cid+":"+v.wid,blob)}
  v.clipDone=null;v.stream?.getTracks().forEach(t=>t.stop());v.stream=null;
  let body=cancel?{op:"voice_cancel",id:v.cid,worker_id:v.wid}:timeout?{op:"voice_timeout",id:v.cid,worker_id:v.wid}:{op:"voice_event",id:v.cid,worker_id:v.wid,event_id:crypto.randomUUID(),message:text};
  state=await api("action",body);
  let c=state.campaigns.find(x=>x.id===v.cid);
  let finished=c?.calls.find(x=>x.worker.id===v.wid);
  lastBoard="";render();
  let closing=finished?.events?.find(e=>e.stage==="Подтверждение не получено"&&e.speaker==="Диспетчер");
  if(closing){$("stage").textContent=closing.text;await speakClosing(closing.text,v);if(voiceRun!==v||v.cancelled)return}
  if(c?.status==="running"){
   v.rec=null;v.recorder=null;$("reply").value="";driveVoice(c,v);
  }else stopMedia();
 }catch(e){err(e.message);stopMedia();render()}
}
async function listen(){
 let v=voiceRun;if(!v||v.cancelled||v.busy||v.listening)return;
 stopBargeMonitor(v);
 if(!localSpeech&&!$("recordClip").checked){v.stream?.getTracks().forEach(t=>t.stop());v.stream=null}
 v.listening=true;clearTimeout(v.speechTimer);clearTimeout(v.timer);
 $("audioStatus").textContent="Ожидаю ответ с микрофона";
 $("stage").textContent=voiceName(v)+" · Ожидаю ваш ответ…";
 v.timer=setTimeout(()=>processResponse("",true),45000);
 if($("recordClip").checked){
  try{
   if(!v.stream)v.stream=await navigator.mediaDevices.getUserMedia({audio:true});
   if(voiceRun!==v||v.cancelled){v.stream?.getTracks().forEach(t=>t.stop());return}
   let chunks=[],r=new MediaRecorder(v.stream);v.recorder=r;
   v.clipDone=new Promise(resolve=>{r.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};r.onstop=()=>resolve(new Blob(chunks,{type:r.mimeType||"audio/webm"}))});r.start();
  }catch(e){err("Запись аудио недоступна. Проверьте разрешение микрофона.")}
 }
 if(localSpeech){await startLocalRecognition(v);return}
 const SR=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(!SR){err("Распознавание речи в этом браузере недоступно. Используйте текстовый ответ или откройте приложение в Chrome.");return}
 try{
  let rec=new SR();v.rec=rec;rec.lang="ru-RU";rec.interimResults=true;rec.continuous=false;
  rec.onresult=e=>{
   if(v.cancelled||v.busy||voiceRun!==v)return;
   let text=Array.from(e.results).map(x=>x[0].transcript).join(" ").trim();
   $("reply").value=text;
   if(e.results[e.results.length-1].isFinal)processResponse(text);
  };
  rec.onerror=()=>{if(!v.cancelled&&!v.busy)err("Микрофон или распознавание недоступны. Можно повторить включение или ввести ответ текстом.")};
  rec.start();
 }catch(e){err("Не удалось включить распознавание. Используйте текстовый ответ.")}
}
function speakAndListen(text){
 let v=voiceRun;if(!v)return;
 $("stage").textContent=voiceName(v)+" · Озвучивание сообщения…";
 $("audioStatus").textContent="Подключаю микрофон для перебивания…";
 if(!("speechSynthesis" in window)){err("Синтез речи недоступен.");listen();return}
 speechSynthesis.cancel();
 let u=makeUtterance(text);
 v.utterance=u;
 u.onstart=()=>{
  if(voiceRun!==v||v.utterance!==u)return;
  startBargeMonitor(v,()=>{
   if(voiceRun!==v||v.utterance!==u||v.busy)return;
   v.utterance=null;clearTimeout(v.speechTimer);speechSynthesis.cancel();listen();
  });
  clearTimeout(v.speechTimer);v.speechTimer=setTimeout(()=>{if(voiceRun===v&&!v.listening){v.utterance=null;speechSynthesis.cancel();listen()}},Math.max(30000,text.length*180));
 };
 u.onend=()=>{if(voiceRun===v&&!v.cancelled&&v.utterance===u){v.utterance=null;listen()}};
 u.onerror=()=>{if(voiceRun===v&&!v.cancelled&&!v.busy&&v.utterance===u){v.utterance=null;err("Озвучивание недоступно. Текст сообщения показан выше.");listen()}};
 v.speechTimer=setTimeout(()=>{if(voiceRun===v&&!v.listening){speechSynthesis.cancel();listen()}},15000);
 speechSynthesis.speak(u);
}
function voiceName(v){
 return state.campaigns.find(c=>c.id===v.cid)?.calls.find(x=>x.worker.id===v.wid)?.worker.name||"Работник";
}
$("interrupt").onclick=()=>{if(!voiceRun)return;voiceRun.utterance=null;if("speechSynthesis" in window)speechSynthesis.cancel();listen()};
$("cancelCall").onclick=()=>processResponse("",false,true);
$("listenAgain").onclick=()=>{if(!voiceRun)return;voiceRun.listening=false;try{voiceRun.rec?.abort()}catch{};if(voiceRun.recorder?.state==="recording")voiceRun.recorder.stop();listen()};
$("endVoice").onclick=async()=>{let id=voiceRun?.cid;stopMedia();if(id)await act("stop",{id})};
$("textReply").onsubmit=e=>{e.preventDefault();processResponse($("reply").value)};

