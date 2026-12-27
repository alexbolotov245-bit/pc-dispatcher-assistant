const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

async function run() {
  const events = [], responses = [], players = [], timers = {}, handlers = {}, callHandlers = {};
  const names = ["SessionCreated", "SessionUpdated", "InputAudioBufferSpeechStarted",
    "ConversationItemInputAudioTranscriptionCompleted", "ResponseOutputAudioTranscriptDone"];
  const client = {
    addEventListener(name, fn) { handlers[name] = fn; },
    sessionUpdate() {}, responseCreate(value) { responses.push(value); }, sendMediaTo() {}, clearMediaBuffer() {}, close() {}
  };
  let start, seq = 0;
  const call = {addEventListener(name, fn) { callHandlers[name] = fn; }, sendMediaTo() {}, hangup() {}};
  const ctx = {
    require() {}, Modules: {OpenAI: 1, ApplicationStorage: 2}, AppEvents: {Started: "started"},
    CallEvents: {Connected: "connected", Disconnected: "disconnected", Failed: "failed"},
    PlayerEvents: {PlaybackFinished: "played", Error: "error"}, URLPlayerRequestMethod: {POST: "POST"},
    OpenAI: {RealtimeAPIEvents: Object.fromEntries(names.map(n => [n, n])),
      async createRealtimeAPIClient() { return client; }},
    VoxEngine: {addEventListener(_, fn) { start = fn; },
      customData() { return "00000000-0000-0000-0000-000000000001"; },
      getSecretValue() { return "default"; }, callPSTN() { return call; },
      createURLPlayer(request) {
        const listeners = {};
        const player = {request, listeners, addEventListener(n, f) { listeners[n] = f; },
          sendMediaTo() {}, stop() {}};
        players.push(player); return player;
      }, sendMediaBetween() {}, terminate() {}},
    Net: {async httpRequestAsync(url, opts) {
      const body = JSON.parse(opts.postData);
      if (url.endsWith("/bootstrap")) return {code: 200, text: JSON.stringify({phone: "+70000000001", name: "Соколов", message: "Инструктаж", phrase: "Да, я буду"})};
      if (url.endsWith("/events")) events.push(body);
      return {code: 200, text: JSON.stringify({finished: body.type === "worker", result: "confirmed"})};
    }},
    Crypto: {hmac_sha256() { return "signature"; }}, Logger: {write() {}},
    uuidgen() { return String(++seq); }, setTimeout(fn, delay) { timers[delay] = fn; return delay; }, clearTimeout(id) { delete timers[id]; }
  };
  vm.runInNewContext(fs.readFileSync("voximplant/dispatcher.js", "utf8"), ctx);
  await start();
  await callHandlers.connected();
  handlers.SessionCreated();
  handlers.SessionUpdated();
  handlers.SessionUpdated();
  assert.equal(players.length, 1);
  assert.match(JSON.parse(players[0].request.body.text).input, /Инструктаж/);
  assert.equal(JSON.parse(players[0].request.body.text).voice, "cedar");
  players[0].listeners.played({});
  await new Promise(resolve => setImmediate(resolve));
  handlers.InputAudioBufferSpeechStarted();
  handlers.ConversationItemInputAudioTranscriptionCompleted({
    data: {customEvent: "conversation.item.input_audio_transcription.completed",
      payload: {transcript: "Соколов, да, я буду"}}
  });
  await new Promise(resolve => setImmediate(resolve));
  assert.match(JSON.parse(players[1].request.body.text).input, /Подтверждение принято/);
  handlers.ResponseOutputAudioTranscriptDone({
    data: {customEvent: "response.output_audio_transcript.done", payload: {transcript: "Подтверждение получено."}}
  });
  await new Promise(resolve => setImmediate(resolve));
  players[1].listeners.played({});
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(events.map(e => e.type), ["connected", "assistant", "worker", "assistant", "assistant", "ended"]);
  assert.equal(events[2].text, "Соколов, да, я буду");
}
run().catch(error => { console.error(error); process.exitCode = 1; });
