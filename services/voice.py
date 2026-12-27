"""Provider-independent streaming session controller."""
import asyncio
from typing import Protocol, AsyncIterator

class Speech(Protocol):
    def synthesize(self, text: str) -> AsyncIterator[bytes]: ...

class AudioSink(Protocol):
    async def send(self, chunk: bytes): ...
    async def clear(self): ...

class Playback:
    """Cancel synthesis and flush queued telephone audio on barge-in."""
    def __init__(self, speech: Speech, sink: AudioSink):
        self.speech, self.sink = speech, sink
        self.task = None
        self.lock = asyncio.Lock()

    async def _play(self, text):
        async for chunk in self.speech.synthesize(text):
            await self.sink.send(chunk)

    async def interrupt(self):
        async with self.lock:
            await self._cancel()

    async def _cancel(self):
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            self.task = None
        await self.sink.clear()

    async def say(self, text):
        async with self.lock:
            await self._cancel()
            self.task = asyncio.create_task(self._play(text))
        return self.task

async def dialogue_session(message, playback, responses, emit, timeout=12, repeats=1):
    """responses yields final recognized utterances; caller signals barge-in via interrupt."""
    from services.dialogue import PROMPT, classify, outcome
    await playback.say("Здравствуйте! Я AI-помощник диспетчера. "+message+" "+PROMPT)
    iterator=responses.__aiter__()
    try:
        for attempt in range(repeats+1):
            try:
                literal=await asyncio.wait_for(anext(iterator),timeout)
            except (asyncio.TimeoutError, StopAsyncIteration):
                await emit({"stage":"timeout","result":"unconfirmed"})
                return
            await playback.interrupt()
            label=classify(literal)
            await emit({"stage":"answer","text":literal,"classification":label})
            if label=="repeat" and attempt<repeats:
                await playback.say(message+" "+PROMPT)
                continue
            color,result=outcome(label)
            await emit({"stage":"finished","color":color,"result":result})
            return
    finally:
        await playback.interrupt()

