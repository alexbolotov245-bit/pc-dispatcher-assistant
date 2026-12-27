// Local Vosk streaming, PCM16 mono at 16 kHz. No audio is persisted by the speech service.
function createBargeDetector(){
 let baseline=0.006,elapsed=0,voiced=0;
 return (rms,ms)=>{
  elapsed+=ms;
  if(elapsed<350){baseline=0.8*baseline+0.2*rms;return false}
  let threshold=Math.max(0.018,baseline*2.8+0.004);
  if(rms>threshold)voiced+=ms;
  else{voiced=Math.max(0,voiced-ms*2);baseline=0.97*baseline+0.03*rms}
  return voiced>=260;
 };
}
function stopBargeMonitor(v){
 if(!v)return;
 v.monitorToken=null;
 if(v.monitorProcessor){v.monitorProcessor.onaudioprocess=null;try{v.monitorProcessor.disconnect()}catch{}}
 try{v.monitorSource?.disconnect();v.monitorGain?.disconnect()}catch{}
 if(v.monitorContext&&v.monitorContext.state!=="closed")v.monitorContext.close().catch(()=>{});
 v.monitorProcessor=null;v.monitorContext=null;
}
async function startBargeMonitor(v,onBarge){
 if(!navigator.mediaDevices?.getUserMedia){$("audioStatus").textContent="Голосовое перебивание недоступно в этом браузере.";return}
 let token=Symbol();v.monitorToken=token;
 try{
  let stream=v.stream||await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
  if(v.monitorToken!==token||voiceRun!==v||v.cancelled){
   if(stream!==v.stream)stream.getTracks().forEach(t=>t.stop());return;
  }
  v.stream=stream;
  let AC=window.AudioContext||window.webkitAudioContext;if(!AC)return;
  let ctx=new AC(),src=ctx.createMediaStreamSource(stream),proc=ctx.createScriptProcessor(1024,1,1),gain=ctx.createGain();
  v.monitorContext=ctx;v.monitorSource=src;v.monitorProcessor=proc;v.monitorGain=gain;gain.gain.value=0;
  let detect=createBargeDetector(),ring=[],rate=ctx.sampleRate;
  proc.onaudioprocess=e=>{
   if(v.monitorToken!==token)return;
   let input=e.inputBuffer.getChannelData(0),energy=0;
   for(let a of input)energy+=a*a;
   for(let pos=0;pos<input.length;pos+=rate/16000){
    let a=Math.max(-1,Math.min(1,input[Math.min(input.length-1,Math.floor(pos))]));
    ring.push(Math.round(a*32767));
   }
   if(ring.length>12000)ring.splice(0,ring.length-12000);
   if(detect(Math.sqrt(energy/input.length),input.length/rate*1000)){
    if(localSpeech)v.bargePcm=new Int16Array(ring);
    stopBargeMonitor(v);onBarge();
   }
  };
  src.connect(proc);proc.connect(gain);gain.connect(ctx.destination);await ctx.resume();
  if(v.monitorToken===token)$("audioStatus").textContent="Микрофон включён · можно перебить голосом";
 }catch(e){if(v.monitorToken===token){stopBargeMonitor(v);$("audioStatus").textContent="Для голосового перебивания разрешите микрофон или нажмите «Перебить и ответить»."}}
}
function stopLocalRecognition(v){
 if(!v)return;
 v.localStopped=true;
 v.abortSpeech?.abort();
 if(v.processor){v.processor.onaudioprocess=null;try{v.processor.disconnect()}catch{}}
 try{v.source?.disconnect();v.gain?.disconnect()}catch{}
 if(v.context&&v.context.state!=="closed")v.context.close().catch(()=>{});
 v.processor=null;v.context=null;
}
async function startLocalRecognition(v){
 try{
  if(!v.stream)v.stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}});
  if(voiceRun!==v||v.cancelled){v.stream.getTracks().forEach(t=>t.stop());return}
  const AC=window.AudioContext||window.webkitAudioContext;
  if(!AC)throw Error("AudioContext недоступен");
  v.localStopped=false;v.abortSpeech=new AbortController();v.session=crypto.randomUUID();
  let ctx=new AC();v.context=ctx;
  let src=ctx.createMediaStreamSource(v.stream),proc=ctx.createScriptProcessor(4096,1,1),gain=ctx.createGain();
  v.source=src;v.processor=proc;v.gain=gain;gain.gain.value=0;
  let samples=[],heard=false,lastVoice=performance.now(),started=lastVoice,queue=Promise.resolve(),finishing=false;
  const post=async (pcm,final=false)=>{
   let res=await fetch("/api/v1/recognize/"+v.session+"?final="+final,{method:"POST",body:pcm,signal:v.abortSpeech.signal});
   if(!res.ok)throw Error("Локальное распознавание недоступно.");
   return res.json();
  };
  if(v.bargePcm){
   let pcm=v.bargePcm;v.bargePcm=null;
   queue=queue.then(()=>post(pcm)).catch(e=>{if(!v.localStopped)err("Не удалось передать начало реплики.")});
   heard=true;lastVoice=performance.now();
  }
  const fail=e=>{
   if(v.localStopped||voiceRun!==v)return;
   stopLocalRecognition(v);err(e.message+" Используйте текстовый ответ.");
  };
  function finish(){
   if(finishing||v.localStopped)return;finishing=true;proc.onaudioprocess=null;
   queue=queue.then(async()=>{
    if(samples.length)await post(new Int16Array(samples));
    let r=await post(new Uint8Array(0),true);
    if(voiceRun!==v||v.localStopped)return;
    if(r.text){$("reply").value=r.text;await processResponse(r.text)}
    else await processResponse("",true);
   }).catch(fail);
  }
  proc.onaudioprocess=e=>{
   if(v.localStopped||finishing)return;
   let input=e.inputBuffer.getChannelData(0),rate=ctx.sampleRate,now=performance.now(),energy=0;
   for(let a of input)energy+=a*a;
   if(Math.sqrt(energy/input.length)>0.012){heard=true;lastVoice=now}
   const ratio=rate/16000;
   for(let pos=0;pos<input.length;pos+=ratio){
    let i=Math.min(input.length-1,Math.floor(pos)),a=Math.max(-1,Math.min(1,input[i]));
    samples.push(Math.round(a*32767));
   }
   while(samples.length>=8000){
    let pcm=new Int16Array(samples.splice(0,8000));
    queue=queue.then(async()=>{
     if(v.localStopped)return;
     let r=await post(pcm);
     if(r.text){$("reply").value=r.text;$("stage").textContent="Распознаю: "+r.text}
    }).catch(fail);
   }
   if((heard&&now-lastVoice>1600)||now-started>25000)finish();
  };
  src.connect(proc);proc.connect(gain);gain.connect(ctx.destination);
  await ctx.resume();
  $("stage").textContent="Слушаю вас · локальное распознавание";
 }catch(e){
  if(voiceRun===v&&!v.cancelled){stopLocalRecognition(v);err("Не удалось включить микрофон. Разрешите доступ или введите ответ текстом.")}
 }
}

