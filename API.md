# Fish Voice client setup

The Spark serves text chat, English synthesis, transcription and live voice calls. The client owns history, memory, tool approval and execution. The gateway supports a subset of the OpenAI Chat Completions and audio APIs. See [openapi.yaml](openapi.yaml) for the HTTP contract. Use the existing browser app to test a live conversation.

## Connect a client

| Setting | Value |
| --- | --- |
| Base URL on the Spark | `http://127.0.0.1:8795/v1` |
| Base URL on Wi-Fi | `https://SPARK_LAN_IP:9443/v1` |
| Authorization | `Bearer <client key>` |
| Chat model | `fish-realtime1-mini-thinker-q4km-mtp-gb10` |
| TTS model | `phonon-13.3m-en` |
| Voice | `phonon-adi` (default when installed), `phonon-marlowe` or `phonon-tilly` |
| Transcription model | `fish-transcribe` |
| Realtime model | `fish-realtime1-mini` |

Follow the [Wi-Fi setup](README.md#wi-fi-access) to provision HTTPS and trust the Fish Voice CA. Use the actual IPv4 address printed by `./status.sh`. The client that makes the network request needs to trust the CA. For Studio this can be the backend process. A browser trust setting may have no effect there.

Create each key once on the Spark. The command prints the private file location. Existing keys are never overwritten.

```bash
python3 scripts/api_keys.py list
python3 scripts/api_keys.py create studio
python3 scripts/api_keys.py create pi
```

Each key allows chat, readiness and all audio operations. Deliver each file to its intended client privately. Keep keys out of Git, browser scripts and URLs. To replace a key, create another name, switch the client, then run `python3 scripts/api_keys.py revoke OLD_NAME`. Revocation affects new requests and handshakes immediately. Established calls run until closed.

On the client, point these variables at the Spark address, a private copy of the client key and the public CA certificate.

```bash
export FISH_BASE_URL=https://SPARK_LAN_IP:9443/v1
export FISH_API_KEY="$(cat "$HOME/.config/fish-chat/voice.key")"
export FISH_CA="$PWD/fish-voice-ca.crt"
curl --fail-with-body --cacert "$FISH_CA" \
  -H "Authorization: Bearer $FISH_API_KEY" "$FISH_BASE_URL/models"
curl --fail-with-body --cacert "$FISH_CA" \
  -H "Authorization: Bearer $FISH_API_KEY" "$FISH_BASE_URL/audio/speech" \
  -H 'Content-Type: application/json' \
  -d '{"model":"phonon-13.3m-en","voice":"phonon-tilly","input":"Hello from the Spark.","response_format":"wav"}' \
  --output hello.wav
curl --fail-with-body --cacert "$FISH_CA" \
  -H "Authorization: Bearer $FISH_API_KEY" "$FISH_BASE_URL/audio/transcriptions" \
  -F model=fish-transcribe -F file=@hello.wav
```

### Fish Chat and other chat clients

Use the same base URL and client key for Chat Completions, voice and readiness. Fish Chat reads its own server-side configuration from `.env`. No SSH forwarding or model-manager credential is needed.

```bash
API_BASE_URL=https://SPARK_LAN_IP:9443/v1
API_KEY_FILE=$HOME/.config/fish-chat/voice.key
API_CA_FILE=$HOME/.config/fish-chat/fish-voice-ca.crt
CHAT_MODEL=fish-realtime1-mini-thinker-q4km-mtp-gb10
```

Use the configured Thinker ID from model discovery when it differs from the example. For a streaming test, use the client variables from above.

```bash
curl --fail-with-body --cacert "$FISH_CA" -H "Authorization: Bearer $FISH_API_KEY" "$FISH_BASE_URL/ready"
curl --no-buffer --fail-with-body --cacert "$FISH_CA" -H "Authorization: Bearer $FISH_API_KEY" \
  -H 'Content-Type: application/json' "$FISH_BASE_URL/chat/completions" \
  -d '{"model":"fish-realtime1-mini-thinker-q4km-mtp-gb10","messages":[{"role":"user","content":"Say hello."}],"stream":true}'
```

### Thinking controls

| Operation | Default | Control |
| --- | --- | --- |
| Chat completions, including tool selection and answers based on tool results | On | `chat_template_kwargs.enable_thinking` per request |
| Realtime calls | Off | `session.enable_thinking` per connection |
| HTTP and live input transcription | Off | Fixed |

Chat clients can omit the option for thinking or send a JSON boolean. For example, this Python SDK request opts out for a short reply.

```python
reply = client.chat.completions.create(
    model=model,
    messages=[{"role": "user", "content": "Say hello."}],
    extra_body={"chat_template_kwargs": {"enable_thinking": False}},
)
```

For research, omit the override or set it to `true` on every step. The client runs its search tools and returns results as tool messages. The gateway forwards the model’s separate `reasoning_content` field when present. Render or speak only `message.content` or streaming `delta.content`. Read function calls from `tool_calls`. The gateway discards `reasoning_content` and `reasoning` when clients replay assistant history. Reasoning counts toward the completion token limit. A low limit can leave no room for the answer.

For a Realtime WebSocket, send this Fish extension before the first turn or between turns.

```json
{"type":"session.update","session":{"enable_thinking":true}}
```

Read the effective switch from `session.created` or `session.updated`. Send `false` to turn it off. Omitting it in later updates keeps the current value. The next model request uses the new setting. Thinking can delay the first spoken words. Voice replies and transcripts exclude reasoning.

### Unsloth Studio

On builds with [external Read Aloud](https://github.com/unslothai/unsloth/pull/9214), save an OpenAI-compatible connection with the Fish base URL and the Studio key. Under **Settings → Voice → Custom endpoint**, choose the saved connection, TTS model and voice above. Keep your existing chat provider selected for chat. Try **Read Aloud** on a short answer. Studio's default WAV format works with this endpoint. Voice input and hands-free mode depend on the installed Studio version.

### Pi

Pi extensions choose their own audio providers. For [pi-omni](https://github.com/khimaros/pi-omni), configure the voice provider in the shell that launches Pi. Use the Pi key and CA from the connection example above. Check the extension's version and configuration before installing third-party code.

```bash
export NODE_EXTRA_CA_CERTS="$FISH_CA"
export PI_VOICE_BASE_URL="$FISH_BASE_URL"
export PI_VOICE_API_KEY="$FISH_API_KEY"
export PI_VOICE_STT_MODEL=fish-transcribe
export PI_VOICE_TTS_MODEL=phonon-13.3m-en
export PI_VOICE_TTS_VOICE=phonon-adi  # use phonon-marlowe on installations without Adi
```

Set these voice variables separately from any chat provider credentials. Pi-omni opens a separate Pi session per browser tab. Attaching speech to an already running terminal session requires an extension with that capability. The server never executes Pi tools.

## Behavior and limits

- `GET /v1/models` lists the local chat, Realtime, TTS and transcription model IDs. `GET /v1/audio/voices` returns the installed IDs and display names in `voices` and the current voice ID in `default`. Omit `voice` in speech requests or new Realtime sessions to use the server default.
- `GET /v1/ready` returns the component flags `atd`, `thinker` and `phonon`, plus `sessions` and `capacity` for voice. Check the flags even on a 200 response. The original browser keeps its own `/api/ready` endpoint.
- `POST /v1/chat/completions` accepts a text conversation, optional function definitions and tool results. Only the configured Thinker is available. Choose JSON or set `stream: true` for SSE deltas ending with `[DONE]`. Requests are capped at 1 MiB and three concurrent chat generations. Use `max_tokens` or `max_completion_tokens` from 1 to 8,192, with a default of 4,096. One completion is supported. Chat and readiness require a Bearer key even on loopback.
- `POST /v1/audio/speech` accepts up to 4,096 characters. MP3 is the default. Both MP3 and raw mono 24 kHz signed PCM16 little-endian stream as audio becomes available. WAV is buffered for its length header. With `stream_format: "sse"`, concatenate the decoded base64 `audio` fields of `speech.audio.delta` events until `speech.audio.done`. Speed ranges from 0.25 to 4. Style instructions are unsupported.
- `POST /v1/audio/transcriptions` accepts multipart `file` and `model`, with optional `language=en` and `response_format=json` or `text`. Use WAV, MP3, Ogg, FLAC, WebM or M4A with a supported audio codec. The cap is 10 MiB and 60 seconds. No timestamp, diarization or streaming transcription support. The existing Thinker transcribes with a prompt. Check important wording before authorizing actions.
- `tts-1` and `whisper-1` are compatibility aliases for Phonon and the Fish transcriber. All inference remains local. The service permits two simultaneous HTTP requests per audio operation and four Realtime calls. Synthesis shares one CPU worker across calls and API requests. Use short phrases for responsiveness. Retry HTTP 429 after a delay.
- `wss://SPARK_LAN_IP:9443/v1/realtime?model=fish-realtime1-mini` accepts a Bearer header during the WebSocket handshake. Send `session.update`, then continuous base64 PCM16 audio, including silence, using `input_audio_buffer.append`. Fish detects turns automatically and streams `response.output_audio.delta`. Set `session.audio.input.transcription.model` to `fish-transcribe` for optional `conversation.item.input_audio_transcription.completed` events. This adds a parallel model request per turn. Response generation proceeds independently of the transcript. This implementation uses automatic turns and WebSockets. WebRTC, manual commit and provider-specific delegation protocols are outside its scope.
- The original browser uses its existing LAN password. Loopback model discovery, metrics and local Realtime calls remain available to other processes on the Spark. The two HTTP audio operations and voice discovery require a key even on loopback. Do not expose the loopback service directly. Cross-origin browser requests are rejected.

## SparkDash and Prometheus

On the local Spark add LLM ports **8100** and **8795**. SparkDash needs access to the Spark's loopback interface. Its host-network Docker deployment supports this. No key is required for these read-only probes.

| Port | What SparkDash reads |
| --- | --- |
| 8100 | Thinker llama.cpp slots and generation activity. The manager assigns the port, so verify it after redeploying the model. Short requests may finish between polls. |
| 8795 | Gateway model list, active work and p95 completed request duration via the vLLM-compatible Prometheus fields. SparkDash may label the gateway vLLM. |

The gateway p95 mixes chat, HTTP synthesis, transcription and Realtime turns, including output delivery. It is distinct from the delay before speech starts. Inspect the full metrics locally.

```bash
curl -fsS http://127.0.0.1:8795/metrics
curl -fsS http://127.0.0.1:8100/metrics
```

The first endpoint includes `fish_voice_sessions`, `fish_voice_calls_total`, outcomes by operation, generated audio seconds, duration histograms and first-audio histograms. Streaming chat reports time to first chunk in `fish_voice_chat_first_chunk_seconds`. Realtime first audio starts at the server's speech-stopped event and ends at the first outgoing audio packet, which may be a holding phrase. It excludes end-of-turn detection and client playback delay. The second endpoint provides the model's cumulative `llamacpp:tokens_predicted_total`. Counters reset on process restart. The gateway metrics have fixed labels and contain no recordings, text, keys, addresses or session IDs. SparkDash reads a subset of these metrics. The complete voice series are available to a Prometheus scraper on loopback.

## Verification on the Spark

With LAN active and keys named `studio` and `pi`, run from the repository root. Tests use bundled demo audio and local inference.

```bash
source scripts/env.sh
python3 tests/lan.py
"$R/gateway/bin/python" tests/api.py
mkdir -p "$R/sdk"
uv venv --python 3.12 "$R/sdk/python"
uv pip install --python "$R/sdk/python/bin/python" 'openai[realtime]==3.74.1'
(cd "$R/sdk" && npm install --ignore-scripts openai@7.79.0 ws@8.23.4)
"$R/sdk/python/bin/python" tests/sdk.py
NODE_EXTRA_CA_CERTS="$R/lan/fish-voice-ca.crt" node tests/sdk.cjs
```
