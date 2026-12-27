const test=require("node:test");
const assert=require("node:assert/strict");
const fs=require("node:fs");
const vm=require("node:vm");
const source=fs.readFileSync("public/local-speech.js","utf8");

test("speech interruption requires sustained energy above the noise floor",()=>{
 const scope={};vm.runInNewContext(source,scope);
 const detect=scope.createBargeDetector();
 for(let i=0;i<5;i++)assert.equal(detect(.006,80),false);
 assert.equal(detect(.08,80),false);
 assert.equal(detect(.006,80),false);
 for(let i=0;i<3;i++)assert.equal(detect(.08,80),false);
 assert.equal(detect(.08,80),true);
});

test("monitor stops and retains local pre-roll on interruption",async()=>{
 let processor,closed=false,stopped=false;
 const stream={getTracks:()=>[{stop:()=>{stopped=true}}]};
 class AudioContext {
  constructor(){this.sampleRate=16000;this.state="running";this.destination={}}
  createMediaStreamSource(){return {connect(){},disconnect(){}}}
  createScriptProcessor(){return processor={connect(){},disconnect(){},onaudioprocess:null}}
  createGain(){return {gain:{value:0},connect(){},disconnect(){}}}
  async resume(){}
  async close(){this.state="closed";closed=true}
 }
 const v={},scope={window:{AudioContext},navigator:{mediaDevices:{getUserMedia:async()=>stream}},voiceRun:v,localSpeech:true,Int16Array,Symbol,Math,$:()=>({textContent:""})};
 vm.runInNewContext(source,scope);
 let interrupted=false;
 await scope.startBargeMonitor(v,()=>{interrupted=true});
 function frame(amplitude){
  let data=new Float32Array(1024).fill(amplitude);
  processor.onaudioprocess?.({inputBuffer:{getChannelData:()=>data}});
 }
 for(let i=0;i<6;i++)frame(.006);
 for(let i=0;i<5;i++)frame(.08);
 assert.equal(interrupted,true);
 assert.equal(closed,true);
 assert.equal(stopped,false);
 assert.ok(v.bargePcm.length>0);
});
