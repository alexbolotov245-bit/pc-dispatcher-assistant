const $=id=>document.getElementById(id);
let localSpeech=false,realtimeVoice=false,phoneOnly=false,phoneAvailable=false;let state={workers:[],campaigns:[]},selected=new Set(),knownWorkers=new Set(),viewed=null,localDemo=false,lastBoard="";
const results={confirmed:"Подтверждено",negative:"Отрицательный ответ",unconfirmed:"Нет подтверждения",not_connected:"Нет соединения",stopped:"Остановлено"};
function el(tag,txt,cls){let e=document.createElement(tag);if(txt!=null)e.textContent=txt;if(cls)e.className=cls;return e}
function dot(color){return el("span",null,"dot "+color)}
function err(t){$("error").textContent=t}
async function api(path,body,key){
 if(localDemo)return demoApi(path,body,key);
 let r=await fetch("/api/v1/"+path,{method:body?"POST":"GET",headers:body?{"Content-Type":"application/json",...(key?{"Idempotency-Key":key}:{})}:{},body:body?JSON.stringify(body):undefined});
 if(r.status===401){
  if(path!=="login")showLogin();
  throw Error(path==="login"?"Неверный пароль":"Войдите в систему");
 }
 let data=await r.json();if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Ошибка запроса");return data;
}
async function act(op,extra={}){
 try{err("");state=await api("action",{op,...extra},crypto.randomUUID());if(op==="clear")await clipStore("clear").catch(()=>{});render();return true}
 catch(e){err(e.message);return false}
}
function resultCard(x,c){
 let card=el("div",null,"resultCard");
 if(!x){card.append(el("span","—","muted"));return card}
 let head=el("div");head.append(dot(x.color),el("b",x.worker.name+" · "+(results[x.result]||"Ожидание результата")));card.append(head);
 if(x.reason?.startsWith("user_cancelled"))card.append(el("div","Вызов отменён пользователем","muted"));
 if(x.reason==="model_quota_exhausted")card.append(el("div","Обзвон остановлен: исчерпан баланс OpenAI API. Пополните баланс перед новым запуском.","muted"));
 else if(x.reason?.startsWith("model_"))card.append(el("div","Голосовой сервис недоступен. Обзвон остановлен.","muted"));
 if(x.dial_count)card.append(el("div","Попыток набора: "+x.dial_count,"muted"));
 let ev=x.events||[], first=ev[0],answer=[...ev].reverse().find(e=>e.speaker==="Работник"&&e.text);
 if(first)card.append(el("div",new Date(first.time*1000).toLocaleTimeString("ru-RU"),"muted"));
 if(answer)card.append(el("div",answer.text,"quote"));
 if(ev.some(e=>e.text)){
  let details=el("details"),summary=el("summary","Расшифровка");details.append(summary);
  for(const e of ev.filter(e=>e.text))details.append(el("p",e.speaker+" · "+e.text));
  card.append(details);
 }
 if(x.attempt_history?.length){
  let history=el("details");history.append(el("summary","Предыдущие попытки"));
  for(const [i,a] of x.attempt_history.entries()){
   history.append(el("p","Попытка "+(i+1)+" · "+(results[a.result]||"Без результата")));
   for(const e of (a.events||[]).filter(e=>e.text))history.append(el("p",e.speaker+" · "+e.text));
  }
  card.append(history);
 }
 if(c?.mode==="voice"){
  clipStore("get",c.id+":"+x.worker.id).then(blob=>{
   if(!blob||!card.isConnected)return;let a=el("audio");a.controls=true;a.src=URL.createObjectURL(blob);card.append(a);
  }).catch(()=>{});
 }
 return card;
}
function liveCampaigns(){
 return state.active_session?state.campaigns.filter(c=>c.session_id===state.active_session):[];
}
function resumableCampaign(){
 return liveCampaigns().find(c=>c.mode==="voice"&&c.status==="stopped"&&(
  c.resumable||c.paused_index==null&&c.calls.some(x=>!x.events?.length&&x.result==="stopped")
 ));
}
function dialAttempts(){
 let n=Number($("dialAttempts").value);
 return Number.isInteger(n)&&n>=1&&n<=10?n:3;
}
function retryCandidates(){
 let latest=new Map(),live=new Set(state.workers.map(w=>w.id));
 for(const c of liveCampaigns())for(const x of c.calls){
  let id=x.worker.id;if(!latest.has(id))latest.set(id,x);
 }
 return [...latest].filter(([id,x])=>live.has(id)&&["not_connected","negative","unconfirmed"].includes(x.result)).map(([id])=>id);
}
function connectionLabel(x){
 if(x.result==="not_connected")return "Нет соединения";
 if((x.events||[]).some(e=>e.stage?.startsWith("Соединение")))return "Соединение есть";
 return "Соединение не подтверждено";
}
function milestones(x){
 let events=x.events||[],out=[],seen=new Set();
 for(const e of events){
  let stage=e.stage||"",kind=stage.startsWith("Набор номера")||stage==="Дозвон"?"Набор номера":
   stage.startsWith("Соединение")?"Соединение":
   ["Чтение сообщения","Сообщение"].includes(stage)?"Чтение сообщения":
   ["Завершено","Нет соединения","Молчание","Обрыв","Время ожидания истекло","Вызов отменён пользователем","Остановлено"].includes(stage)?stage:null;
  if(kind&&!seen.has(kind)){
   if(["Завершено","Молчание","Обрыв","Время ожидания истекло","Вызов отменён пользователем","Остановлено"].includes(kind)&&seen.has("Соединение")&&x.result&&!seen.has("Итог")){
    out.push({...e,stage:x.result==="confirmed"?"Подтверждение получено":"Подтверждение не получено"});
    seen.add("Итог");
   }
   seen.add(kind);out.push({...e,stage:kind})
  }
 }
 return out;
}
function renderMissedReport(current,running){
 let panel=$("missedReport"),list=$("missedList");
 panel.hidden=!!running||!current.length;list.replaceChildren();
 if(panel.hidden)return;
 let latest=new Map();
 for(const c of current)for(const x of c.calls)if(!latest.has(x.worker.id))latest.set(x.worker.id,{x,c});
 let missed=[...latest.values()].filter(({x,c})=>x.result==="not_connected"&&(x.dial_count||1)>=(c.dial_attempts||3));
 if(!missed.length){list.append(el("p","Недозвонов после установленного числа попыток нет."));return}
 for(const {x} of missed)list.append(el("p",x.worker.name+" · Попыток набора: "+(x.dial_count||1)));
}
function sessionCard(s){
 let card=el("details",null,"sessionCard"),summary=el("summary");
 let campaigns=(s.campaign_ids||[]).map(id=>state.campaigns.find(c=>c.id===id)).filter(Boolean);
 let latest=new Map();
 for(const c of campaigns)for(const x of c.calls)latest.set(x.worker.id,x);
 let calls=[...latest.values()],confirmed=calls.filter(x=>x.result==="confirmed").length;
 let connected=calls.filter(x=>connectionLabel(x)==="Соединение есть").length;
 summary.append(el("b",new Date(s.created*1000).toLocaleString("ru-RU")),el("span"," · Закрыто · "+calls.length+" работников · На связи "+connected+" · Подтвердили "+confirmed));
 card.append(summary,el("p","Вопрос: "+s.message));
 for(const c of campaigns){
  let block=el("div",null,"sessionCampaign");
  block.append(el("b","Попытка · "+new Date(c.created*1000).toLocaleTimeString("ru-RU")),el("p","Сообщение: "+c.message));
  for(const x of c.calls){
   let row=el("div",null,"sessionResult");
   row.append(el("b",x.worker.name),el("span",connectionLabel(x)+" · "+(results[x.result]||"Нет результата")),resultCard(x,c));
   block.append(row);
  }
  card.append(block);
 }
 return card;
}
function render(){
 for(const w of state.workers)if(!knownWorkers.has(w.id)){knownWorkers.add(w.id);selected.add(w.id)}
 let current=liveCampaigns(),c=current[0];
 let signature=JSON.stringify([state.workers,state.active_session,state.sessions,state.campaigns.map(item=>[item.id,item.status,item.calls])]);
 if(signature!==lastBoard){
  lastBoard=signature;
  let open=new Set(Array.from(document.querySelectorAll(".boardRow details[open]")).map(x=>x.closest(".boardRow").dataset.id));
  let board=$("boardRows");board.replaceChildren();
  let workers=[...state.workers];
  for(const x of c?.calls||[])if(!workers.some(w=>w.id===x.worker.id))workers.push(x.worker);
  for(const w of workers){
   // On the live board retain the most recent call for each worker across retries.
   // An explicitly opened history entry remains a snapshot of that campaign.
   let owner=current.find(item=>item.calls.some(a=>a.worker.id===w.id));
   let x=owner?.calls.find(a=>a.worker.id===w.id), live=state.workers.some(a=>a.id===w.id);
   let row=el("div",null,"boardRow");row.dataset.id=w.id;
   let person=el("div",null,"personCell"),line=el("div",null,"personLine");
   line.append(el("b",w.name),el("span",w.phone,"phoneNumber"));
   let label=el("label",null,"selectCall"),check=el("input");check.type="checkbox";check.setAttribute("aria-label","Звонить: "+w.name);check.checked=selected.has(w.id);check.disabled=!live;
   let labelText=el("span",check.checked?"Звонить · Да":"Звонить · Нет");
   check.onchange=()=>{check.checked?selected.add(w.id):selected.delete(w.id);labelText.textContent=check.checked?"Звонить · Да":"Звонить · Нет"};
   label.append(check,labelText);line.append(label);person.append(line);
   if(live){let del=el("button","Удалить","deleteWorker");del.onclick=async()=>{if(await act("delete",{id:w.id}))selected.delete(w.id)};person.append(del)}
   else person.append(el("span","Из истории","muted"));
   let progress=el("div",null,"progressCell");
   if(!x)progress.append(el("span","—","muted"));
   else{
    progress.append(el("b",x.result?"Завершено":x.stage.includes("Уточнение")||x.stage.includes("Повтор сообщения")?"Диалог":x.stage,"stageLabel"));
    for(const e of milestones(x)){
     let step=el("div",null,"step");step.append(el("small",new Date(e.time*1000).toLocaleTimeString("ru-RU")),el("span",e.stage));progress.append(step)
    }
   }
   let result=resultCard(x,owner);row.append(person,progress,result);board.append(row);
   if(open.has(w.id))result.querySelector("details")?.setAttribute("open","");
  }
  if(!workers.length)board.append(el("p","Добавьте получателей, чтобы начать обзвон.","empty"));
 }
 let running=state.campaigns.find(x=>x.status==="running");
 renderMissedReport(current,running);
 $("start").disabled=!!running||!state.workers.length||(phoneOnly&&!phoneAvailable);
 $("repeat").disabled=!!running||!state.workers.some(w=>selected.has(w.id))||(phoneOnly&&!phoneAvailable);
 $("stop").disabled=!running;
 $("smartRetry").disabled=(phoneOnly&&(!phoneAvailable||!!running))||!!voiceRun||!(running?.mode==="voice"||resumableCampaign()||retryCandidates().length);
 $("closeSession").disabled=!state.active_session;
 $("historyList").replaceChildren();
 let closed=(state.sessions||[]).filter(s=>s.status==="closed");
 for(const session of closed)$("historyList").append(sessionCard(session));
 if(!closed.length)$("historyList").append(el("p","Закрытых обзвонов пока нет."));
}
$("add").onsubmit=async e=>{
 e.preventDefault();
 const button=$("add").querySelector("button");button.disabled=true;$("addStatus").textContent="Добавляем…";
 try{
  if(await act("add",{name:$("name").value,phone:$("phone").value})){
   $("name").value="";$("phone").value="";$("addStatus").textContent="Получатель добавлен."; $("name").focus();
  }else $("addStatus").textContent=$("error").textContent||"Не удалось добавить получателя.";
 }finally{button.disabled=false}
};
$("start").onclick=()=>startVoice(state.workers.filter(w=>selected.has(w.id)).map(w=>w.id));
$("repeat").onclick=()=>startVoice([...selected].filter(id=>state.workers.some(w=>w.id===id)));
$("smartRetry").onclick=async()=>{
 if(voiceRun)return;
 let c=state.campaigns.find(x=>x.status==="running"&&x.mode==="voice");
 if(c&&!phoneOnly){viewed=null;attachVoice(c);return}
 let paused=resumableCampaign();
 if(paused&&!phoneOnly){
  if(!await act("resume_voice",{id:paused.id}))return;
  c=state.campaigns.find(x=>x.id===paused.id&&x.status==="running");
  if(c){viewed=null;attachVoice(c)}
  return;
 }
 if(retryCandidates().length)startVoice($("phoneMode").checked?retryCandidates():[],!$("phoneMode").checked);
};
$("dialAttempts").onchange=()=>{ $("dialAttempts").value=dialAttempts();render() };
$("stop").onclick=async()=>{let c=state.campaigns.find(x=>x.status==="running");stopMedia();if(c)await act("stop",{id:c.id})};
$("history").onclick=()=>{$("historyPanel").hidden=!$("historyPanel").hidden};
$("closeSession").onclick=async()=>{
 if(!state.active_session)return;
 stopMedia();
 if(await act("close_session")){
  viewed=null;lastBoard="";$("message").value="";$("phrase").value="Да, я буду";phraseEdited=false;
  $("historyPanel").hidden=false;render();
 }
};
$("clear").onclick=async()=>{if(confirm("Удалить всю историю и аудиофрагменты?")){viewed=null;await act("clear")}};
function showLogin(){
 const main=document.querySelector("main");main.hidden=true;main.inert=true;
 $("login").hidden=false;$("logout").hidden=true;
}
function showWorkspace(){
 $("login").hidden=true;$("loginError").textContent="";$("password").value="";
 const main=document.querySelector("main");main.hidden=false;main.inert=false;
 $("logout").hidden=localDemo;
}
$("login").onsubmit=async e=>{
 e.preventDefault();$("loginError").textContent="";
 try{await api("login",{password:$("password").value});if(await refresh())showWorkspace()}
 catch(x){$("loginError").textContent=x.message}
};
$("logout").onclick=async()=>{
 try{await api("logout",{});if(typeof stopMedia==="function")stopMedia();
 state={workers:[],campaigns:[]};selected.clear();knownWorkers.clear();lastBoard="";
 showLogin();$("password").focus()}catch(e){err(e.message)}
};
async function refresh(){
 try{state=await api("state");render();if(typeof syncVoice==="function")syncVoice();return true}
 catch(e){err(e.message);return false}
}
async function boot(){
 let cfg=await fetch("/api/v1/config").then(r=>r.json());localDemo=cfg.browserDemo;localSpeech=cfg.localSpeech;realtimeVoice=cfg.realtimeVoice;
 phoneOnly=!!cfg.phoneOnly;phoneAvailable=!!cfg.telephonyEnabled;
 if(phoneOnly){
  $("phoneMode").checked=phoneAvailable;
  $("phoneOption").hidden=true;$("realtimeOption").hidden=true;
  $("recordClip").closest("label").hidden=true;
  document.querySelector(".mode").textContent=phoneAvailable?"● Телефонный обзвон · Voximplant":"● Телефония недоступна";
  document.querySelector("footer").textContent="ПЧ · Телефонный обзвон через Voximplant";
  $("voiceHint").textContent=phoneAvailable
   ?"Сообщение прозвучит в телефонном звонке. Перед запуском подтвердите получателей и предел попыток."
   :"Телефония не настроена. Запуск звонков недоступен.";
 }else if(cfg.telephonyEnabled){$("phoneOption").hidden=false;$("phoneMode").onchange=()=>{
  let active=$("phoneMode").checked;
  document.querySelector(".mode").textContent=active?"● Телефонный обзвон · Voximplant":"● Симуляция без телефонных звонков";
  document.querySelector("footer").textContent=active?"ПЧ · Телефонный режим · Вызовы только после подтверждения получателей":"ПЧ · Симуляция голосового обзвона · Телефонные звонки не выполняются";
  $("voiceHint").textContent=active?"Реальные звонки через Voximplant. Голос Cedar и расшифровка передаются OpenAI. Список номеров будет показан перед запуском.":"Симуляция разговора через микрофон. Реальные телефонные звонки не выполняются. Аудиозапись включается отдельно.";
 };}
 if(realtimeVoice&&!phoneOnly){
  $("realtimeOption").hidden=false;
  $("voiceHint").textContent="Голос Cedar. Во время ответа диспетчера микрофон остаётся включённым для перебивания. Когда Cedar выбран, звук микрофона и сообщение передаются OpenAI. Телефонные звонки пока не выполняются.";
 }
 if(localDemo&&!phoneOnly)document.querySelector(".mode").textContent="● Браузерная симуляция";
 if(await refresh())showWorkspace();else if($("login").hidden){document.querySelector("main").hidden=false;document.querySelector("main").inert=false}
}
boot().catch(e=>{showLogin();$("loginError").textContent="Не удалось загрузить приложение. Обновите страницу."});
setInterval(()=>{if(state.campaigns.some(c=>c.status==="running"))refresh()},1500);

