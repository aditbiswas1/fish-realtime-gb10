"""End-to-end smoke test using the official Python client and the trusted LAN CA."""
import io
import os
from pathlib import Path
import wave

from openai import OpenAI

root = Path(__file__).resolve().parents[1]
r = root / ".runtime"
lan = r / "lan"
os.environ["SSL_CERT_FILE"] = str(lan / "fish-voice-ca.crt")
client = OpenAI(api_key=(r / "keys/studio.key").read_text().strip(),
                base_url=f"https://{(lan / 'address').read_text().strip()}:9443/v1",
                max_retries=0, timeout=45)
models = {m.id for m in client.models.list()}
assert {"fish-realtime1-mini", "fish-transcribe", "phonon-13.3m-en"} <= models
model = next(name for name in models if "thinker" in name)
messages = [{"role":"user", "content":"Reply with the word ready."}]
assert client.chat.completions.create(model=model, messages=messages, max_completion_tokens=512).choices
with client.chat.completions.create(model=model, messages=messages, stream=True, max_tokens=512) as stream:
    assert "".join(c.choices[0].delta.content or "" for c in stream if c.choices)
print("Chat Completions and streamed deltas passed.")
for fmt in ("wav", "pcm", "mp3"):
    data = client.audio.speech.create(model="phonon-13.3m-en", voice="phonon-tilly",
                                      input="Hello, how are you?", response_format=fmt, speed=1.1).content
    assert len(data) > 3000
    if fmt == "wav":
        with wave.open(io.BytesIO(data)) as audio:
            assert audio.getframerate() == 24000 and audio.getnchannels() == 1 and audio.getsampwidth() == 2
    elif fmt == "mp3":
        assert data.startswith((b"\xff", b"ID3"))
    else:
        assert len(data) % 2 == 0 and any(data)
    print(fmt, len(data), "bytes")
clip = root / "web/src/demo/picnic.wav"
result = client.audio.transcriptions.create(model="fish-transcribe", file=clip)
assert "picnic" in result.text.lower() and "sandwich" in result.text.lower(), result
print("Transcribed demo:", result.text)
client.close()
