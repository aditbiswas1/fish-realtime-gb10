"""Private LAN and loopback API regression checks using a disposable client key."""
import asyncio
from io import BytesIO
from pathlib import Path
import secrets
import ssl
import subprocess
import sys
import wave

import aiohttp
import av

ROOT = Path(__file__).resolve().parents[1]
R = ROOT / ".runtime"
LOCAL = "http://127.0.0.1:8795"
LAN = "https://" + (R / "lan/address").read_text().strip() + ":9443"
SPEECH = "/v1/audio/speech"
ASR = "/v1/audio/transcriptions"


async def main(token, revoke):
    tls = ssl.create_default_context(cafile=R / "lan/fish-voice-ca.crt")
    auth = {"Authorization": "Bearer " + token}
    bad = {"Authorization": "Bearer fish-" + "x" * 43}
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=tls)) as http:
        async def check(path, status=200, headers=auth, base=LAN, **kwargs):
            method = "POST" if path in (SPEECH, ASR) else "GET"
            async with http.request(method, base + path, headers=headers, **kwargs) as resp:
                assert resp.status == status, (path, resp.status, status)
                return await resp.read()

        for url in ("/v1/models", "/v1/audio/voices", "/v1/realtime", SPEECH, ASR):
            await check(url, 401, bad)
            await check(url, 401, {})
        await check("/", 401)
        await check("/metrics", 401)
        await check("/v1/models", 403, dict(auth, Origin="https://unrelated.invalid"))
        await check("/v1/realtime?model=unknown", 400)
        await check(SPEECH, 401, {}, LOCAL)
        await check(ASR, 401, {}, LOCAL)
        await check("/v1/models", 200, {}, LOCAL)
        assert b"phonon-tilly" in await check("/v1/audio/voices")
        params = dict(input="Hello, this is a voice test.", model="phonon-13.3m-en", voice="phonon-marlowe")
        for patch in [dict(input=""), dict(input="a" * 4097), dict(voice="../voice"),
                      dict(response_format="other"), dict(speed=0), dict(speed=True), dict(model="bad")]:
            assert b'"error"' in await check(SPEECH, 400, json=params | patch)
        await check(SPEECH, 400, data=b"{", headers=dict(auth, **{"Content-Type": "application/json"}))
        await check(SPEECH, 413, json=params | {"input": "a" * 70000})
        await check(ASR, 400, json={})

        async def transcribe(data, status=200):
            body = aiohttp.FormData()
            body.add_field("file", data, filename="test.wav", content_type="audio/wav")
            body.add_field("model", "fish-transcribe")
            body.add_field("response_format", "text")
            return await check(ASR, status, data=body)

        await transcribe(b"not audio", 400)
        for seconds in (1, 61):
            buf = BytesIO()
            with wave.open(buf, "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", ""))
                w.writeframes(bytes(32000 * seconds))
            text = await transcribe(buf.getvalue(), 413 if seconds > 60 else 200)
            if seconds == 1:
                assert not text
        data = await check(SPEECH, json=params)
        with av.open(BytesIO(data), format="mp3") as audio:
            assert sum(f.samples for f in audio.decode(audio=0)) > 12000
        assert b"hello" in (await transcribe(data)).lower()
        sizes = []
        for speed in (0.8, 1.4):
            sizes.append(len(await check(SPEECH, json=params | {"speed": speed, "response_format": "pcm"})))
        assert sizes[0] > sizes[1]
        metrics = await check("/metrics", headers={}, base=LOCAL)
        assert b"fish_voice_speech_first_audio_seconds_count" in metrics
        assert b"vllm:e2e_request_latency_seconds_count" in metrics
        assert token.encode() not in metrics and b"voice test" not in metrics
        revoke()
        await check("/v1/models", 401)
        print("API auth, revocation, invalid requests, upload limits, silence, MP3, tempo and metrics passed.")


if __name__ == "__main__":
    name = "test-" + secrets.token_hex(8)
    path = R / "keys" / (name + ".key")

    def manage(action):
        subprocess.run([sys.executable, ROOT / "scripts/api_keys.py", action, name],
                       check=True, stdout=subprocess.DEVNULL)

    manage("create")
    try:
        asyncio.run(main(path.read_text().strip(), lambda: manage("revoke")))
    finally:
        if path.exists():
            manage("revoke")
