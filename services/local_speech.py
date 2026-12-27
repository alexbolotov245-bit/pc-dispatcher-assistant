"""Optional offline speech adapters. Models are supplied by the operator."""
import json, asyncio

class VoskSTT:
    def __init__(self, model_path, sample_rate=16000):
        from vosk import Model, KaldiRecognizer
        self.model=Model(model_path)
        self.recognizer=KaldiRecognizer(self.model,sample_rate)
    def feed(self, pcm16):
        if self.recognizer.AcceptWaveform(pcm16):
            return {"final":True,"text":json.loads(self.recognizer.Result()).get("text","")}
        return {"final":False,"text":json.loads(self.recognizer.PartialResult()).get("partial","")}
    def finish(self):
        return json.loads(self.recognizer.FinalResult()).get("text","")

class PiperTTS:
    def __init__(self, model_path):
        from piper import PiperVoice
        self.voice=PiperVoice.load(model_path)
        self.sample_rate=self.voice.config.sample_rate
    async def synthesize(self,text):
        iterator=iter(self.voice.synthesize(text))
        def next_chunk():
            return next(iterator,None)
        while True:
            chunk=await asyncio.to_thread(next_chunk)
            if chunk is None: return
            yield chunk.audio_int16_bytes

