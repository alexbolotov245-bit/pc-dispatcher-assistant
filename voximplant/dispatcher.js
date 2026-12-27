// Bind this scenario to the VOX_RULE_ID routing rule. No audio recording.
// Secrets in Voximplant: OPENAI_API_KEY, DISPATCHER_GATEWAY_URL,
// DISPATCHER_GATEWAY_SECRET, DISPATCHER_CALLER_ID.
require(Modules.OpenAI);
require(Modules.ApplicationStorage);
// Net and Crypto are built-in VoxEngine namespaces, not optional modules.

let correlationId, gateway, signingKey, callerId, modelKey;
let pendingEvents = Promise.resolve();

async function post(path, value, timeout = 10) {
  const body = JSON.stringify(value);
  const timestamp = String(Math.floor(Date.now() / 1000));
  const signature = Crypto.hmac_sha256(signingKey, timestamp + "." + body);
  const response = await Net.httpRequestAsync(gateway + path, {
    method: "POST", postData: body, timeout,
    headers: {"Content-Type": "application/json", "X-Event-Time": timestamp, "X-Event-Signature": signature}
  });
  if (response.code < 200 || response.code >= 300) throw Error("Gateway HTTP " + response.code);
  return JSON.parse(response.text);
}

function emit(type, extra = {}) {
  const event = {event_id: uuidgen(), correlation_id: correlationId, type, ...extra};
  pendingEvents = pendingEvents.catch(() => {}).then(() => post("/api/v1/events", event));
  return pendingEvents;
}

// Voximplant wraps the provider event in data.payload. Accept the unwrapped
// form as well for older SDK versions.
function payload(event) {
  let data = event?.data ?? event ?? {};
  if (typeof data === "string") {
    try { data = JSON.parse(data); } catch (_) { return {}; }
  }
  return data?.payload ?? data;
}

// Exercise the voice connection without creating a PSTN leg.
async function diagnoseVoice(id) {
  const report = {stage: "starting"};
  let client, done = false, timeout;
  async function finish(stage, code) {
    if (done) return;
    done = true;
    if (timeout) clearTimeout(timeout);
    report.stage = stage;
    if (typeof code === "number") report.code = code;
    try { await ApplicationStorage.put(id, JSON.stringify(report), 300); } catch (_) {}
    try { client?.close(); } catch (_) {}
    VoxEngine.terminate();
  }
  timeout = setTimeout(() => finish("timeout"), 20000);
  try {
    client = await OpenAI.createRealtimeAPIClient({
      apiKey: modelKey, model: "gpt-realtime-2.1",
      onWebSocketClose: event => finish("socket_closed", Number(event?.code))
    });
    client.addEventListener(OpenAI.RealtimeAPIEvents.SessionCreated, () => {
      report.created = true;
      client.sessionUpdate({session: {
        type: "realtime", model: "gpt-realtime-2.1", reasoning: {effort: "low"},
        output_modalities: ["audio"],
        audio: {input: {transcription: {model: "gpt-4o-mini-transcribe", language: "ru"},
          turn_detection: {type: "semantic_vad", interrupt_response: true}}, output: {voice: "cedar"}}
      }});
    });
    client.addEventListener(OpenAI.RealtimeAPIEvents.SessionUpdated, () => finish("updated"));
    client.addEventListener(OpenAI.RealtimeAPIEvents.Error, event => {
      const error = payload(event)?.error;
      report.error = String(error?.code || error?.type || "session_error").slice(0, 80);
      finish("error");
    });
  } catch (_) { await finish("creation_failed"); }
}

// Explicit no-PSTN diagnostic. Only status codes are stored; no credentials or phone numbers.
async function diagnose(id) {
  const report = {stage: "start", hmacHex: false};
  try {
    report.hmacHex = Crypto.hmac_sha256("diagnostic-key", "diagnostic-data").toLowerCase() === "985501c5ac3cf7618778f08d04273da9e70f30aa617d0940aa5e77b677ce1596";
    report.configured = Boolean(gateway && signingKey && modelKey && callerId);
    if (gateway) {
      const health = await Net.httpRequestAsync(gateway + "/healthz", {timeout: 10});
      report.health = health.code;
      try {
        await post("/api/v1/bootstrap", {correlation_id: "00000000-0000-0000-0000-000000000000"});
        report.bootstrap = 200;
      } catch (error) {
        report.bootstrap = Number(String(error).match(/Gateway HTTP (-?\d+)/)?.[1] ?? -999);
      }
    }
    report.stage = "complete";
  } catch (_) { report.stage = "failed"; }
  try { await ApplicationStorage.put(id, JSON.stringify(report), 300); }
  catch (_) { Logger.write("Diagnostic storage failed"); }
  VoxEngine.terminate();
}

VoxEngine.addEventListener(AppEvents.Started, async () => {
  // Session data and secrets are read after the session has started.
  correlationId = VoxEngine.customData();
  gateway = (VoxEngine.getSecretValue("DISPATCHER_GATEWAY_URL") || "").replace(/\/$/, "");
  signingKey = VoxEngine.getSecretValue("DISPATCHER_GATEWAY_SECRET");
  callerId = VoxEngine.getSecretValue("DISPATCHER_CALLER_ID");
  modelKey = VoxEngine.getSecretValue("OPENAI_API_KEY");
  if (/^diagvoice:[a-f0-9-]{36}$/.test(correlationId || "")) {
    await diagnoseVoice(correlationId);
    return;
  }
  if (/^diag:[a-f0-9-]{36}$/.test(correlationId || "")) {
    await diagnose(correlationId);
    return;
  }
  let call, client, connected = false, ended = false, timer, closingTimer, controlTimer, failures = 0, finished = false;
  let speechPending = false, voiceStarted = false, player = null;
  async function finish(reason) {
    if (ended) return;
    ended = true;
    if (timer) clearTimeout(timer);
    if (closingTimer) clearTimeout(closingTimer);
    if (controlTimer) clearTimeout(controlTimer);
    if (player) { const current = player; player = null; try { current.stop(); } catch (_) {} }
    if (speechPending && !finished && reason === "disconnected_after_connection") reason = "transcription_unavailable";
    try { await emit("ended", {reason}); } catch (error) { Logger.write("Final event delivery failed: " + error); }
    try { client?.close(); } catch (_) {}
    VoxEngine.terminate();
  }
  function failModel(reason) {
    // Set the terminal reason before hangup fires Disconnected.
    const completion = finish(reason);
    try { call?.hangup(); } catch (_) {}
    return completion;
  }
  function stopPlayback() {
    if (!player) return;
    const current = player;
    player = null;
    try { current.stop(); } catch (_) {}
  }
  // Read the supplied text with Cedar, independently of conversational generation.
  function playText(text, onComplete) {
    const parts = [];
    for (let i = 0; i < text.length; i += 3000) parts.push(text.slice(i, i + 3000));
    function next() {
      if (ended) return;
      if (!parts.length) { onComplete(); return; }
      const part = parts.shift();
      try {
        const current = VoxEngine.createURLPlayer({
          method: URLPlayerRequestMethod.POST, url: "https://api.openai.com/v1/audio/speech",
          headers: [{name: "Authorization", value: "Bearer " + modelKey},
            {name: "Content-Type", value: "application/json"}],
          body: {text: JSON.stringify({model: "gpt-4o-mini-tts", voice: "cedar", input: part, response_format: "mp3"})}
        }, {progressivePlayback: true});
        player = current;
        current.addEventListener(PlayerEvents.PlaybackFinished, event => {
          if (player !== current) return;
          player = null;
          if (event?.error) { failModel("model_error"); return; }
          next();
        });
        current.addEventListener(PlayerEvents.Error, () => {
          if (player === current) { player = null; failModel("model_error"); }
        });
        current.sendMediaTo(call);
      } catch (_) { failModel("model_error"); }
    }
    next();
  }
  async function checkControl() {
    if (ended) return;
    try {
      const control = await post("/api/v1/control", {correlation_id: correlationId}, 4);
      failures = 0;
      if (!control.active) {
        try { call?.hangup(); } catch (_) {}
        await finish("operator_stopped");
        return;
      }
    } catch (_) {
      if (++failures >= 2) {
        try { call?.hangup(); } catch (_) {}
        await finish("control_unavailable");
        return;
      }
    }
    if (!ended) controlTimer = setTimeout(checkControl, 2000);
  }
  try {
    if (!/^[a-f0-9-]{36}$/.test(correlationId)) throw Error("Bad correlation ID");
    const snapshot = await post("/api/v1/bootstrap", {correlation_id: correlationId});
    if (!/^\+[1-9]\d{9,14}$/.test(snapshot.phone)) throw Error("Bad destination");
    if (callerId !== "default" && !/^\+[1-9]\d{9,14}$/.test(callerId)) throw Error("Bad caller ID");
    call = VoxEngine.callPSTN(snapshot.phone, callerId);
    controlTimer = setTimeout(checkControl, 2000);
    call.addEventListener(CallEvents.Failed, event => {
      const code = Number(event?.code);
      const reason = Number.isInteger(code) && code >= 100 && code <= 699
        ? "provider_failed_" + code : "connection_failed";
      finish(reason);
    });
    call.addEventListener(CallEvents.Disconnected, () => finish(connected ? "disconnected_after_connection" : "connection_failed"));
    call.addEventListener(CallEvents.Connected, async () => {
      connected = true;
      try {
        await emit("connected");
        timer = setTimeout(() => { call.hangup(); finish("call_timeout"); }, 120000);
        client = await OpenAI.createRealtimeAPIClient({
          apiKey: modelKey, model: "gpt-realtime-2.1",
          onWebSocketClose: () => { failModel("model_disconnected"); }
        });
        client.addEventListener(OpenAI.RealtimeAPIEvents.Error, event => {
          const code = payload(event)?.error?.code;
          failModel(code === "credit_balance_exhausted" ? "model_quota_exhausted" : "model_error");
        });
        const instructions = "Ты ИИ-помощник диспетчера. Говори по-русски коротко и вежливо. " +
          "Сообщение: " + snapshot.message + " Работник: " + snapshot.name + ". " +
          "Для подтверждения попроси назвать фамилию и сказать: " + snapshot.phrase + ". " +
          "Получай только ясное подтверждение или отказ. На вопрос ответь одним кратким предложением по известным фактам, " +
          "если подробностей нет — направь к руководителю. Не выдумывай факты. " +
          "Не объявляй подтверждение полученным самостоятельно. При неясном ответе коротко уточни фамилию и согласие. " +
          "Не упоминай передачу на проверку администратору или другой системе.";
        client.addEventListener(OpenAI.RealtimeAPIEvents.SessionCreated, () => {
          client.sessionUpdate({session: {
            type: "realtime", model: "gpt-realtime-2.1", instructions,
            reasoning: {effort: "low"}, output_modalities: ["audio"],
            audio: {input: {transcription: {model: "gpt-4o-mini-transcribe", language: "ru",
              prompt: "Русская речь. Ожидаемая фамилия: " + snapshot.name + ". Фраза подтверждения: " + snapshot.phrase + "."},
              turn_detection: {type: "semantic_vad", interrupt_response: true, create_response: false}}, output: {voice: "cedar"}}
          }});
        });
        client.addEventListener(OpenAI.RealtimeAPIEvents.SessionUpdated, () => {
          if (voiceStarted) return;
          voiceStarted = true;
          call.sendMediaTo(client);
          const announcement = "Здравствуйте. Я ИИ-помощник диспетчера. " + snapshot.message +
            ". Для подтверждения назовите вашу фамилию и скажите: " + snapshot.phrase + ".";
          playText(announcement, () => {
            emit("assistant", {text: announcement}).catch(error => Logger.write("Announcement event failed: " + error));
            client.sendMediaTo(call);
          });
        });
        client.addEventListener(OpenAI.RealtimeAPIEvents.InputAudioBufferSpeechStarted, () => {
          speechPending = true;
          if (player && !finished) {
            stopPlayback();
            client.sendMediaTo(call);
          }
          client.clearMediaBuffer();
        });
        client.addEventListener(OpenAI.RealtimeAPIEvents.ConversationItemInputAudioTranscriptionCompleted, event => {
          const data = payload(event), text = data.transcript || data.text;
          if (typeof text === "string" && text.trim()) {
            speechPending = false;
            emit("worker", {text}).then(result => {
            if (result.finished && !finished) {
              finished = true;
              const closing = result.result === "confirmed" ? "Подтверждение принято." :
                result.result === "negative" ? "Отказ зафиксирован." : "Подтверждение не получено. Сообщу диспетчеру.";
              playText(closing, () => {
                emit("assistant", {text: closing}).catch(error => Logger.write("Closing event failed: " + error));
                call.hangup();
                finish("dialogue_complete");
              });
            } else if (!finished) {
              client.responseCreate({instructions: "Ответь кратко на последний вопрос работника по текущему сообщению " +
                JSON.stringify(snapshot.message) + ". Если подробностей нет, направь к руководителю. " +
                "Если ответ неясен, попроси повторить фамилию и сказать " + JSON.stringify(snapshot.phrase) +
                ". Не упоминай администратора и проверку другой системой."});
            }
            }).catch(error => { speechPending = true; Logger.write("Worker event failed: " + error); });
          }
        });
        client.addEventListener(OpenAI.RealtimeAPIEvents.ConversationItemInputAudioTranscriptionFailed, () => {
          failModel("transcription_unavailable");
        });
        client.addEventListener(OpenAI.RealtimeAPIEvents.ResponseOutputAudioTranscriptDone, event => {
          const data = payload(event), text = data.transcript || data.text;
          if (typeof text === "string" && text.trim()) emit("assistant", {text}).then(() => {
          }).catch(error => Logger.write("Assistant event failed: " + error));
        });
      } catch (error) { Logger.write("Voice setup failed: " + error); failModel("model_error"); }
    });
  } catch (error) { Logger.write("Call setup failed: " + error); await finish("setup_error"); }
});
