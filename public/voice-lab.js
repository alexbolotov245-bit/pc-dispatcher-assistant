/* Isolated WebRTC experiment; no campaign or telephony state. */
const lab = {
  pc: null, stream: null, channel: null, configured: false,
  running: false, generation: 0, timer: null, output: null, requestedVoice: null
};
const byId = id => document.getElementById(id);
function labStatus(text) { byId("labStatus").textContent = text; }
function labEvent(text) {
  const li = document.createElement("li");
  li.textContent = new Date().toLocaleTimeString("ru-RU") + " · " + text;
  byId("labEvents").append(li);
}
function labButtons() {
  byId("labStart").disabled = !lab.configured || !byId("consent").checked || lab.running;
  byId("labStop").disabled = !lab.running;
  byId("consent").disabled = lab.running;
  byId("labVoice").disabled = lab.running;
}
function stopLab(message = "Разговор завершён.") {
  lab.generation++;
  clearTimeout(lab.timer);
  lab.running = false;
  if (lab.channel) { lab.channel.onclose = null; lab.channel.close(); }
  if (lab.pc) { lab.pc.onconnectionstatechange = null; lab.pc.close(); }
  if (lab.stream) lab.stream.getTracks().forEach(track => track.stop());
  byId("labAudio").srcObject = null;
  lab.pc = lab.stream = lab.channel = lab.output = null;
  labStatus(message);
  labButtons();
}
function handleLabEvent(e) {
  switch (e.type) {
    case "session.created": {
      const actual = e.session?.audio?.output?.voice || e.session?.voice;
      if (actual) labEvent("Сессия подтвердила голос: " + actual);
      if (actual && actual !== lab.requestedVoice) labStatus("Голос сессии отличается от выбранного: " + actual);
      break;
    }
    case "response.created": {
      const actual = e.response?.audio?.output?.voice;
      if (actual) labEvent("Ответ использует голос: " + actual);
      break;
    }
    case "input_audio_buffer.speech_started":
      labStatus("Слышу вас · перебивание");
      labEvent("Началась речь пользователя");
      break;
    case "input_audio_buffer.speech_stopped":
      labStatus("Обрабатываю реплику");
      break;
    case "output_audio_buffer.cleared":
      labEvent("Остаток старого аудио очищен");
      break;
    case "output_audio_buffer.started":
      labStatus("Помощник говорит · можно перебить");
      break;
    case "output_audio_buffer.stopped":
      labStatus("Слушаю вас");
      break;
    case "conversation.item.input_audio_transcription.completed":
      labEvent("Вы: " + (e.transcript || ""));
      break;
    case "response.output_audio_transcript.delta":
      if (!lab.output) {
        lab.output = document.createElement("li");
        byId("labEvents").append(lab.output);
        lab.output.textContent = "Помощник: ";
      }
      lab.output.textContent += e.delta || "";
      break;
    case "response.output_audio_transcript.done":
      lab.output = null;
      break;
    case "response.done":
      if (e.response?.status === "cancelled") labEvent("Ответ прерван");
      lab.output = null;
      break;
    case "error":
      labEvent("Ошибка голосовой сессии");
      break;
  }
}
async function startLab() {
  if (lab.running || !lab.configured || !byId("consent").checked) return;
  lab.running = true;
  lab.requestedVoice = byId("labVoice").value;
  const generation = ++lab.generation;
  byId("labEvents").replaceChildren();
  labButtons();
  labStatus("Запрашиваю доступ к микрофону…");
  try {
    if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection)
      throw Error("WebRTC недоступен. Откройте страницу на localhost в современном браузере.");
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {echoCancellation: true, noiseSuppression: true, autoGainControl: true}
    });
    if (generation !== lab.generation) { stream.getTracks().forEach(t => t.stop()); return; }
    lab.stream = stream;
    const pc = lab.pc = new RTCPeerConnection();
    pc.ontrack = event => {
      byId("labAudio").srcObject = event.streams[0] || new MediaStream([event.track]);
      byId("labAudio").play().catch(() => labStatus("Нажмите воспроизведение аудио в браузере."));
    };
    pc.onconnectionstatechange = () => {
      if (["failed", "closed"].includes(pc.connectionState)) stopLab("Соединение потеряно.");
    };
    stream.getTracks().forEach(track => pc.addTrack(track, stream));
    const channel = lab.channel = pc.createDataChannel("oai-events");
    channel.onmessage = event => {
      try { handleLabEvent(JSON.parse(event.data)); } catch {}
    };
    channel.onclose = () => { if (lab.running) stopLab("Голосовой канал закрыт."); };
    channel.onopen = () => {
      clearTimeout(lab.timer);
      labEvent("Голосовая сессия открыта");
      labEvent("Запрошен голос: " + lab.requestedVoice);
      channel.send(JSON.stringify({type: "response.create", response: {
        audio: {output: {voice: lab.requestedVoice}}
      }}));
    };
    const offer = await pc.createOffer();
    await pc.setLocalDescription(offer);
    if (generation !== lab.generation) return;
    labStatus("Подключаю голосовую модель…");
    const res = await fetch("/api/v1/voice-lab/session", {
      method: "POST", headers: {"Content-Type": "application/sdp", "X-Voice-Consent": "yes", "X-Voice-Choice": lab.requestedVoice},
      body: offer.sdp, signal: AbortSignal.timeout(30000)
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw Error(data.detail || "Не удалось открыть голосовую сессию.");
    }
    const selected = res.headers.get("X-Selected-Voice");
    if (selected && selected !== lab.requestedVoice) throw Error("Сервер выбрал другой голос: " + selected);
    const sdp = await res.text();
    if (generation !== lab.generation) return;
    await pc.setRemoteDescription({type: "answer", sdp});
    if (channel.readyState !== "open")
      lab.timer = setTimeout(() => stopLab("Голосовой канал не открылся."), 15000);
  } catch (error) {
    if (generation === lab.generation) stopLab(error.message || "Ошибка подключения.");
  }
}
byId("labStart").onclick = startLab;
byId("labStop").onclick = () => stopLab();
byId("consent").onchange = labButtons;
window.addEventListener("pagehide", () => stopLab());
fetch("/api/v1/voice-lab/config").then(r => {
  if (!r.ok) throw Error("Настройки недоступны");
  return r.json();
}).then(cfg => {
  lab.configured = cfg.enabled && cfg.configured;
  byId("labModel").textContent = "Модель: " + cfg.model + " · WebRTC";
  labStatus(lab.configured ? "Готово к подключению." : "На сервере не настроен ключ OpenAI.");
  labButtons();
}).catch(e => labStatus(e.message));
