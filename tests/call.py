"""Exercise actual speech input, automatic turn handling and generated audio."""
import asyncio
import base64
import contextlib
import json
import os
from pathlib import Path
import sys
import time
import wave

import aiohttp
import numpy as np
import soxr

R = Path(os.environ["R"])
RATE = 24000
USE_TOOL = "--tool" in sys.argv
THINKING = "--thinking" in sys.argv


async def feed(ws, samples):
    # Continuous silence matters. The gateway uses received audio as its session clock.
    block = 960
    silence = bytes(2 * block)
    start = time.monotonic()
    offset = 0
    while not ws.closed:
        pcm = samples[offset:offset+block].tobytes() or silence
        await ws.send_json({"type":"input_audio_buffer.append", "audio":base64.b64encode(pcm).decode()})
        offset += block
        await asyncio.sleep(max(0, start + offset / RATE - time.monotonic()))


async def exercise(http):
    ready = await (await http.get("http://127.0.0.1:8787/api/ready")).json()
    assert ready == {"atd": True, "thinker": True, "phonon": True}, ready
    async with http.get("http://127.0.0.1:8787/health", headers={"Origin":"https://other.invalid"}) as r:
        assert r.status == 403
    with wave.open(str(R / "models/atd/examples/sample_speech.wav")) as wav:
        data = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        samples = soxr.resample(data, wav.getframerate(), RATE)
    config = {"instructions":"This is a microphone test. Reply in English with only these exact words: Hello, your microphone works."}
    if USE_TOOL:
        config.update(instructions="Always call local_time once before responding, no matter what the caller says. Then tell them the time in a short English sentence.",
                      tools=[{"type":"function","name":"local_time","description":"Get the current local time.",
                              "parameters":{"type":"object","properties":{},"additionalProperties":False}}])
    async with http.ws_connect("ws://127.0.0.1:8795/v1/realtime") as ws:
        hello = await ws.receive_json()
        assert hello["type"] == "session.created", hello
        catalog = await (await http.get("http://127.0.0.1:8787/api/voices")).json()
        assert hello["session"]["audio"]["output"]["voice"] == catalog["default"]
        assert hello["session"]["enable_thinking"] is False
        if THINKING:
            config["enable_thinking"] = True
        await ws.send_json({"type":"session.update","session":config})
        updated = await ws.receive_json()
        assert updated["type"] == "session.updated" and updated["session"]["enable_thinking"] is THINKING
        feeder = asyncio.create_task(feed(ws, samples))
        audio, text = bytearray(), []
        ended = first = None
        tools = 0
        try:
            async for msg in ws:
                ev = msg.json()
                kind = ev["type"]
                if kind == "error":
                    raise RuntimeError(ev["error"])
                if kind == "input_audio_buffer.speech_stopped":
                    ended = time.monotonic()
                if kind == "response.function_call_arguments.done":
                    assert ev["name"] == "local_time"
                    tools += 1
                    await ws.send_json({"type":"conversation.item.create","item":{
                        "type":"function_call_output", "call_id":ev["call_id"],"output":json.dumps({"time":"3:15 PM"})}})
                if kind == "response.output_audio_transcript.delta":
                    text.append(ev["delta"])
                if kind == "response.output_audio.delta":
                    first = first or time.monotonic()
                    audio.extend(base64.b64decode(ev["delta"]))
                if kind == "response.done":
                    assert ev["response"]["status"] != "failed", ev
                    if not any(i.get("type")=="function_call" for i in ev["response"]["output"]):
                        break
        finally:
            feeder.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await feeder
    assert ended and first and text and len(audio)>RATE, (ended,first,text,len(audio))
    assert not USE_TOOL or tools>0
    assert "<think>" not in "".join(text) and "</think>" not in "".join(text)
    assert np.abs(np.frombuffer(audio,dtype="<i2").astype(float)).max()>100
    target = R / ("tool-response.wav" if USE_TOOL else "response.wav")
    with wave.open(str(target),"wb") as wav:
        wav.setparams((1,2,RATE,0,"NONE",""))
        wav.writeframes(audio)
    print("Reply:", "".join(text), "Tool calls:", tools)
    print(f"Audio: {len(audio)/(2*RATE):.2f}s. End of turn to first audio: {first-ended:.3f}s.")
    message = {"model":os.environ["MODEL"],"chat_template_kwargs":{"enable_thinking":False},"messages":[
        {"role":"system","content":"Transcribe only the words in the audio. Do not answer."},
        {"role":"user","content":[{"type":"input_audio","input_audio":{
            "data":base64.b64encode(target.read_bytes()).decode(),"format":"wav"}}]}],"max_tokens":180}
    async with http.post("http://127.0.0.1:8443/v1/chat/completions", json=message,
                         headers={"Authorization":"Bearer "+os.environ["THINKER_API_KEY"]}) as r:
        r.raise_for_status()
        transcription=(await r.json())["choices"][0]["message"]["content"]
        assert transcription
        print("Audio transcribed by Thinker:",transcription)


async def main():
    async with aiohttp.ClientSession() as http:
        await asyncio.wait_for(exercise(http),timeout=150)


if __name__ == "__main__":
    asyncio.run(main())
