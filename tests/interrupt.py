"""Play another caller turn during a live response and require cancellation."""
import asyncio
import base64
import os
from pathlib import Path
import time
import wave

import aiohttp
import numpy as np
import soxr


async def main():
    with wave.open(str(Path(os.environ['R']) / 'models/atd/examples/sample_speech.wav')) as wav:
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype='<i2')
        clip = soxr.resample(samples, wav.getframerate(), 24000).tobytes()

    async with aiohttp.ClientSession() as http, http.ws_connect('ws://127.0.0.1:8795/v1/realtime') as ws:
        assert (await ws.receive_json())['type'] == 'session.created'
        await ws.send_json({"type": "session.update", "session": {
            "voice": "phonon-tilly", "instructions": "This is a playback test. Count aloud slowly in English from one through thirty in a single sentence."}})
        updated = await ws.receive_json()
        assert updated["type"] == "session.updated"
        assert updated["session"]["audio"]["output"]["voice"] == "phonon-tilly"
        start = time.monotonic()
        playing = asyncio.Event()

        async def feed():
            offset, turn, tick = 0, 1, 0
            while True:
                if turn == 1 and playing.is_set():
                    offset, turn = 0, 2
                chunk = clip[offset:offset+1920] or bytes(1920)
                offset += 1920
                await ws.send_json({"type": "input_audio_buffer.append", "audio": base64.b64encode(chunk).decode()})
                tick += 1
                await asyncio.sleep(max(0, start + .04*tick - time.monotonic()))

        sender = asyncio.create_task(feed())
        try:
            heard = False
            async for msg in ws:
                event = msg.json()
                kind = event["type"]
                if kind == "error":
                    raise RuntimeError(event["error"])
                if kind == "response.output_audio.delta" and not playing.is_set():
                    print("Assistant audio started. Beginning the second caller turn.")
                    playing.set()
                if kind == "input_audio_buffer.speech_started" and playing.is_set():
                    heard = True
                if kind == "response.done":
                    status = event["response"]["status"]
                    print("Response status:", status)
                    assert playing.is_set() and status == "cancelled"
                    if not heard:
                        async with asyncio.timeout(4):
                            while (await ws.receive_json())['type'] != 'input_audio_buffer.speech_started':
                                pass
                    print("Live interruption passed.")
                    return
            raise RuntimeError("Session ended before interruption")
        finally:
            sender.cancel()
            await asyncio.gather(sender, return_exceptions=True)


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=90))
