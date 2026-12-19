"""Private LAN and loopback API regression checks using a disposable client key."""
import asyncio
import json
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
CHAT = "/v1/chat/completions"
READY = "/v1/ready"


async def main(token, revoke):
    tls = ssl.create_default_context(cafile=R / "lan/fish-voice-ca.crt")
    auth = {"Authorization": "Bearer " + token}
    bad = {"Authorization": "Bearer fish-" + "x" * 43}
    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(ssl=tls)) as http:
        async def check(path, status=200, headers=auth, base=LAN, **kwargs):
            method = "POST" if path in (SPEECH, ASR, CHAT) else "GET"
            async with http.request(method, base + path, headers=headers, **kwargs) as resp:
                assert resp.status == status, (path, resp.status, status)
                return await resp.read()

        for url in ("/v1/models", "/v1/audio/voices", "/v1/realtime", SPEECH, ASR, CHAT, READY):
            await check(url, 401, bad)
            await check(url, 401, {})
        await check("/", 401)
        await check("/metrics", 401)
        await check("/v1/models", 403, dict(auth, Origin="https://unrelated.invalid"))
        await check("/v1/realtime?model=unknown", 400)
        await check(READY, 401, {}, LOCAL)
        await check(CHAT, 401, {}, LOCAL)
        await check(CHAT, 403, dict(auth, Origin="https://unrelated.invalid"))
        ready = json.loads(await check(READY))
        assert ready["atd"] and ready["thinker"] and ready["phonon"]
        assert 0 <= ready["sessions"] <= ready["capacity"]
        models = json.loads(await check("/v1/models"))["data"]
        model = next(m["id"] for m in models if "thinker" in m["id"])
        chat = {"model": model, "messages": [{"role":"user","content":"What is 12 minus 5 plus 4? Reply with just the number."}],
                "max_tokens": 512, "temperature": 0}
        for kwargs in (None, [], {"unknown": True}, {"enable_thinking": True, "other": 0},
                       {"enable_thinking": 0}, {"enable_thinking": 1}, {"enable_thinking": "false"},
                       {"enable_thinking": None}):
            await check(CHAT, 400, json=chat | {"chat_template_kwargs": kwargs})
        for patch in ({"model":"not-installed"}, {"messages":[]}, {"stream":"true"},
                      {"max_tokens":0}, {"chat_template":"override"},
                      {"messages":[{"role":"user","content":"hello","reasoning_content":"invalid"}]},
                      {"messages":[{"role":"assistant","content":"hello","reasoning_content":True}]},
                      {"messages":[{"role":"user","content":[{"type":"image_url","image_url":{}}]}]}):
            assert b'"error"' in await check(CHAT, 400, json=chat | patch)
        await check(CHAT, 413, json={**chat, "messages":[{"role":"user", "content":"a" * 1050000}]})
        def reasoning(part):
            return bool(part.get("reasoning_content") or part.get("reasoning"))

        for override in (None, False, True):
            body = chat if override is None else chat | {"chat_template_kwargs": {"enable_thinking": override}}
            expected = override is not False
            reply = json.loads(await check(CHAT, json=body))["choices"][0]["message"]
            assert reply["content"] and reasoning(reply) is expected
            stream = await check(CHAT, json=body | {"stream":True,"stream_options":{"include_usage":True}})
            assert stream.rstrip().endswith(b"data: [DONE]")
            deltas = [choice["delta"] for line in stream.splitlines() if line.startswith(b"data: {")
                      for choice in json.loads(line[6:])["choices"]]
            assert any(d.get("content") for d in deltas)
            assert any(map(reasoning, deltas)) is expected

        # Simulate a client-owned search tool. Replay the complete assistant message.
        tools = [{"type": "function", "function": {
            "name": "search_docs", "description": "Search the example project documentation.",
            "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
        }}]
        messages = [{"role": "user", "content": "Use search_docs to look up the project code on the example project page. Reply with just the code."}]
        research = chat | {"messages": messages, "tools": tools, "max_tokens": 1024}
        selection = json.loads(await check(CHAT, json=research))["choices"][0]["message"]
        call, = selection["tool_calls"]
        assert reasoning(selection) and call["function"]["name"] == "search_docs"
        messages.extend([selection, {"role": "tool", "tool_call_id": call["id"],
                                     "content": "Example project page. The current project code is CEDAR-491."}])
        answer = json.loads(await check(CHAT, json=research))["choices"][0]["message"]
        assert reasoning(answer) and "CEDAR-491" in answer["content"]
        print("Tool selection, assistant message replay and synthesis passed.")

        async def update(ws, config, expected):
            await ws.send_json({"type": "session.update", "session": config})
            event = await ws.receive_json(timeout=5)
            if expected is None:
                assert event["type"] == "error" and event["error"]["type"] == "invalid_request_error"
            else:
                assert event["type"] == "session.updated" and event["session"]["enable_thinking"] is expected

        async with http.ws_connect(LAN + "/v1/realtime", headers=auth) as first, \
                   http.ws_connect(LAN + "/v1/realtime", headers=auth) as second:
            for ws in (first, second):
                assert (await ws.receive_json(timeout=5))["session"]["enable_thinking"] is False
            await update(first, {"enable_thinking": True}, True)
            await update(first, {"enable_thinking": "false"}, None)
            await update(first, {"voice": "phonon-tilly"}, True)
            await update(second, {"instructions": "Speak English."}, False)
            await update(first, {"enable_thinking": False}, False)
        print("Chat thinking defaults, explicit on/off, streaming and isolated voice controls passed.")
        print("Chat, streaming, readiness, model selection, key and request validation passed.")
        await check(SPEECH, 401, {}, LOCAL)
        await check(ASR, 401, {}, LOCAL)
        await check("/v1/models", 200, {}, LOCAL)
        catalog = json.loads(await check("/v1/audio/voices"))
        voices = ["phonon-marlowe", "phonon-tilly"]
        if (R / "models/phonon-custom/adi.safetensors").is_file():
            voices.insert(0, "phonon-adi")
        assert catalog["default"] == voices[0]
        assert [v["id"] for v in catalog["voices"]] == voices
        default_audio = await check(SPEECH, json={"input": "Hello there.", "response_format": "wav", "model": "phonon-13.3m-en"})
        assert default_audio.startswith(b"RIFF") and len(default_audio) > 12000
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
        assert b"fish_voice_chat_first_chunk_seconds_count" in metrics
        assert b"vllm:e2e_request_latency_seconds_count" in metrics
        assert token.encode() not in metrics and b"voice test" not in metrics
        assert b'fish_voice_requests_total{operation="chat",status="completed"}' in metrics
        revoke()
        await check(CHAT, 401, json=chat)
        await check(READY, 401)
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
