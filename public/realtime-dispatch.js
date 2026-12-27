/* One WebRTC session per connected worker. The campaign remains the source of truth. */
function realtimeCurrent(v, pc) {
  return voiceRun === v && !v.cancelled && v.peer === pc;
}

function closeRealtimeCall(v) {
  clearTimeout(v.realtimeTimer);
  clearTimeout(v.realtimeFinishTimer);
  v.realtimeTimer = v.realtimeFinishTimer = null;
  const pc = v.peer, channel = v.channel, stream = v.realtimeStream;
  v.peer = v.channel = v.realtimeStream = null;
  v.starting = false;
  if (channel) { channel.onmessage = channel.onopen = channel.onclose = null; try { channel.close(); } catch {} }
  if (pc) { pc.ontrack = pc.onconnectionstatechange = null; try { pc.close(); } catch {} }
  stream?.getTracks().forEach(track => track.stop());
  $("dispatcherAudio").srcObject = null;
}

async function realtimeFailure(v, pc, message) {
  if (!realtimeCurrent(v, pc)) return;
  const cid = v.cid;
  stopMedia();
  err(message || "Голосовое соединение прервалось. Обзвон можно продолжить.");
  await act("stop", {id: cid});
}

function realtimeQueue(v, work) {
  v.realtimeQueue = (v.realtimeQueue || Promise.resolve()).then(work).catch(error => {
    if (voiceRun === v && v.peer) realtimeFailure(v, v.peer, error.message);
  });
  return v.realtimeQueue;
}

function realtimeNext(v, pc) {
  if (!realtimeCurrent(v, pc) || !v.realtimeFinal) return;
  v.busy = true;
  clearTimeout(v.realtimeFinishTimer);
  v.realtimeFinishTimer = setTimeout(() => {
    if (!realtimeCurrent(v, pc)) return;
    closeRealtimeCall(v);
    const c = state.campaigns.find(item => item.id === v.cid);
    if (c?.status === "running") driveVoice(c, v);
    else stopMedia();
  }, v.audioStopped ? 250 : 12000);
}

async function realtimeUserAnswer(v, text, timeout = false, cancel = false, pc = v.peer) {
  if (voiceRun !== v || v.cancelled || (!cancel && !timeout && !text.trim())) return;
  const workerId = v.wid;
  v.busy = true;
  try {
    const body = cancel ? {op:"voice_cancel",id:v.cid,worker_id:workerId} :
      timeout ? {op:"voice_timeout",id:v.cid,worker_id:workerId} :
      {op:"voice_event",id:v.cid,worker_id:workerId,event_id:crypto.randomUUID(),message:text,external_dialogue:true};
    const updated = await api("action", body, crypto.randomUUID());
    if (voiceRun !== v || v.cancelled) return;
    state = updated;
    lastBoard = ""; render();
    const c = state.campaigns.find(item => item.id === v.cid);
    const current = activeCall(c);
    const ended = cancel || timeout || c?.status !== "running" || current?.worker.id !== workerId;
    if (ended) {
      v.realtimeFinal = true;
      if (cancel || timeout || !pc) {
        closeRealtimeCall(v);
        if (c?.status === "running") driveVoice(c, v);
        else stopMedia();
      } else realtimeNext(v, pc);
    } else {
      v.busy = false;
      clearTimeout(v.realtimeTimer);
      v.realtimeTimer = setTimeout(() => realtimeQueue(v, () => realtimeUserAnswer(v, "", true, false, pc)), 60000);
    }
  } catch (error) {
    if (pc) await realtimeFailure(v, pc, error.message);
    else err(error.message);
  }
}

function realtimeEvent(v, pc, event) {
  if (!realtimeCurrent(v, pc)) return;
  if (event.type === "input_audio_buffer.speech_started") {
    $("audioStatus").textContent = "Слышу работника · озвучивание прерывается";
  } else if (event.type === "output_audio_buffer.started") {
    v.audioStopped = false;
    $("audioStatus").textContent = "Диспетчер говорит · его можно перебить";
  } else if (event.type === "output_audio_buffer.stopped") {
    v.audioStopped = true;
    $("audioStatus").textContent = "Слушаю работника";
    realtimeNext(v, pc);
  } else if (event.type === "response.created") {
    v.audioStopped = false;
  } else if (event.type === "conversation.item.input_audio_transcription.completed") {
    const text = (event.transcript || "").trim();
    if (text) {
      v.audioStopped = false;
      realtimeQueue(v, () => realtimeUserAnswer(v, text, false, false, pc));
    }
  } else if (event.type === "response.output_audio_transcript.done") {
    const text = (event.transcript || "").trim(), workerId = v.wid;
    if (text) realtimeQueue(v, async () => {
      const updated = await api("action", {op:"voice_assistant_event",id:v.cid,worker_id:workerId,
        event_id:crypto.randomUUID(),message:text}, crypto.randomUUID());
      if (voiceRun !== v || v.cancelled) return;
      state = updated; lastBoard = ""; render();
      const c = state.campaigns.find(item => item.id === v.cid);
      if (c && activeCall(c)?.worker.id === workerId) showCurrent(c);
    });
  } else if (event.type === "response.done") {
    if (v.realtimeFinal) realtimeNext(v, pc);
  } else if (event.type === "error") {
    realtimeFailure(v, pc, "Голосовой сервис сообщил об ошибке. Обзвон остановлен, его можно продолжить.");
  }
}

async function startRealtimeCall(c, v) {
  if (v.starting || v.peer || v.cancelled || voiceRun !== v) return;
  v.starting = true;
  v.realtimeFinal = false;
  v.audioStopped = false;
  const workerId = v.wid;
  try {
    if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection)
      throw Error("WebRTC недоступен. Откройте приложение в современном браузере.");
    $("audioStatus").textContent = "Подключаю микрофон и голос Cedar…";
    const stream = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true}});
    if (voiceRun !== v || v.cancelled || v.wid !== workerId) {stream.getTracks().forEach(t=>t.stop());return;}
    v.realtimeStream = stream;
    const pc = new RTCPeerConnection(); v.peer = pc;
    pc.ontrack = event => {
      if (!realtimeCurrent(v, pc)) return;
      const audio = $("dispatcherAudio");
      audio.srcObject = event.streams[0] || new MediaStream([event.track]);
      audio.play().catch(() => err("Нажмите воспроизведение на аудиопанели браузера."));
    };
    pc.onconnectionstatechange = () => {
      if (realtimeCurrent(v, pc) && ["failed","closed"].includes(pc.connectionState))
        realtimeFailure(v, pc, "Голосовое соединение потеряно. Обзвон можно продолжить.");
    };
    stream.getTracks().forEach(track => pc.addTrack(track, stream));
    const channel = pc.createDataChannel("oai-events"); v.channel = channel;
    channel.onmessage = event => {try {realtimeEvent(v, pc, JSON.parse(event.data));} catch {}};
    channel.onclose = () => {
      if (realtimeCurrent(v, pc)) realtimeFailure(v, pc, "Голосовой канал закрылся. Обзвон можно продолжить.");
    };
    channel.onopen = () => {
      if (!realtimeCurrent(v, pc)) return;
      $("audioStatus").textContent = "Диспетчер говорит · его можно перебить";
      channel.send(JSON.stringify({type:"response.create",response:{audio:{output:{voice:"cedar"}}}}));
    };
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    if (!realtimeCurrent(v, pc)) return;
    const response = await fetch("/api/v1/dispatcher-voice/session", {
      method:"POST",headers:{"Content-Type":"application/json","X-Voice-Consent":"yes"},
      body:JSON.stringify({sdp:offer.sdp,campaign_id:v.cid,worker_id:workerId}),signal:AbortSignal.timeout(30000)
    });
    if (!response.ok) {
      const detail = await response.json().catch(()=>({}));
      throw Error(detail.detail || "Не удалось подключить голос Cedar.");
    }
    const sdp = await response.text();
    if (!realtimeCurrent(v, pc)) return;
    await pc.setRemoteDescription({type:"answer",sdp});
    v.starting = false;
    v.realtimeTimer = setTimeout(() => realtimeQueue(v, () => realtimeUserAnswer(v,"",true,false,pc)), 60000);
  } catch (error) {
    if (voiceRun === v && v.peer) await realtimeFailure(v, v.peer, error.message);
    else if (voiceRun === v) {stopMedia(); err(error.message); await act("stop",{id:c.id});}
  }
}
