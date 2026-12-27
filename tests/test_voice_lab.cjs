const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");

test("WebRTC session handles interruption and releases microphone", async () => {
  const elements = new Map();
  function element(id) {
    if (!elements.has(id)) elements.set(id, {
      textContent: "", checked: id === "consent", disabled: false, value: id === "labVoice" ? "sage" : "",
      children: [], append(x) { this.children.push(x); },
      replaceChildren() { this.children = []; },
      play: async () => {}
    });
    return elements.get(id);
  }
  let channel, peer, stopped = false;
  class Peer {
    constructor() { peer = this; }
    addTrack() {}
    createDataChannel() {
      return channel = {readyState: "connecting", sent: [], send(x) {this.sent.push(JSON.parse(x));}, close() {}};
    }
    async createOffer() { return {sdp: "v=0"}; }
    async setLocalDescription() {}
    async setRemoteDescription() {}
    close() { this.closed = true; }
  }
  const stream = {getTracks: () => [{stop() { stopped = true; }}]};
  const scope = {
    document: {getElementById: element, createElement: () => element(Symbol())},
    window: {RTCPeerConnection: Peer, addEventListener() {}},
    RTCPeerConnection: Peer,
    navigator: {mediaDevices: {getUserMedia: async () => stream}},
    fetch: async url => url.endsWith("/config")
      ? {ok: true, json: async () => ({enabled: true, configured: true, model: "test"})}
      : {ok: true, headers: {get: () => "sage"}, text: async () => "v=0"},
    AbortSignal: {timeout: () => undefined},
    setTimeout: () => 1, clearTimeout() {}, Date
  };
  vm.runInNewContext(fs.readFileSync("public/voice-lab.js", "utf8"), scope);
  await new Promise(resolve => setImmediate(resolve));
  await scope.startLab();
  channel.readyState = "open";
  channel.onopen();
  assert.equal(channel.sent[0].type, "response.create");
  assert.equal(channel.sent[0].response.audio.output.voice, "sage");
  channel.onmessage({data: JSON.stringify({type: "input_audio_buffer.speech_started"})});
  assert.match(element("labStatus").textContent, /перебивание/);
  channel.onmessage({data: JSON.stringify({type: "output_audio_buffer.cleared"})});
  assert.ok(element("labEvents").children.length >= 3);
  scope.stopLab();
  assert.equal(stopped, true);
  assert.equal(peer.closed, true);
});
