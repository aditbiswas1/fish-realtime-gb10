# Fish Voice on NVIDIA GB10

Fish Voice runs a browser voice assistant on a single 128 GB DGX Spark. It pairs Fish Realtime1-Mini turn detection and reasoning with Phonon 13.3M for English speech. The setup adapts the [ShardioLabs hybrid recipe](https://github.com/shardiolabs/recipes/tree/c0e453e9b8630b12ba1be6d8148ab826128c4b3b/custom/fish-realtime1-mini-duplex-gb10). Models, inference, turn detection and speech synthesis run on the Spark. The browser captures and plays audio. No cloud inference key is needed.

## Quick start

Start on an Ubuntu 24.04 ARM64 GB10 with CUDA 13, Python 3.12, Git, CMake, GCC, curl, uv, the Hugging Face CLI and a systemd user session. First review the [Phonon model terms](https://huggingface.co/gradium/phonon-13.3m-en) and accept them with your Hugging Face account. The model is for noncommercial use.

```bash
git clone https://github.com/aditbiswas1/fish-realtime-gb10.git
cd fish-realtime-gb10
hf auth login
./setup.sh
./start.sh
```

Open [Fish Voice](http://127.0.0.1:8787/) on the Spark. Select **Play sample** to try a three-turn conversation without granting microphone access. For another device, use Wi-Fi access or SSH below.

## Chat and voice API for Fish Chat, Pi and Unsloth Studio

Use the [client setup guide](API.md) to create separate API keys, connect Read Aloud or a Pi voice extension, and monitor the service with SparkDash. The [OpenAPI contract](openapi.yaml) covers text Chat Completions, readiness, speech, transcription, models and voices. The existing browser demo needs no API key.

The API base URL is `http://127.0.0.1:8795/v1` on the Spark or `https://SPARK_LAN_IP:9443/v1` on the private LAN. The browser still uses its password. API clients use Bearer keys. The Prometheus endpoint at `http://127.0.0.1:8795/metrics` is local only.

## Use an existing installation

```bash
cd ~/fish-realtime-gb10
./status.sh
./start.sh
```

## Wi-Fi access

To enable private HTTPS, replace `SPARK_LAN_IP` below with the Spark’s active private IPv4 address on a /24 network. On the Spark, run

```bash
./scripts/lan.sh SPARK_LAN_IP
./start.sh
```

Caddy binds to that address on port 9443, restricts access to the local /24, authenticates browser user `fish`, forwards Bearer API requests to the gateway for validation, and proxies HTTPS and secure WebSockets through a private Unix socket. Inference services stay on loopback. The script verifies Caddy’s checksum, generates a password and local certificate authority (CA), and reuses both on subsequent starts. It leaves your firewall, router and system trust settings unchanged.

On a client computer, replace `USER@SPARK_HOST` with your SSH target. Verify the host identity before copying the public CA certificate and retrieving the password.

```bash
scp USER@SPARK_HOST:fish-realtime-gb10/.runtime/lan/fish-voice-ca.crt .
ssh USER@SPARK_HOST 'cat ~/fish-realtime-gb10/.runtime/lan/password'
```

Trust the public certificate for websites in your browser or OS trust settings. Protect the Spark account and keep the CA private key on the Spark. A trusted CA can certify other sites on your device. Remove the trust entry when you stop using this setup.

Open the HTTPS URL printed by `./status.sh` and sign in as `fish`. LAN access persists across app restarts. Reserve the address in your router if DHCP changes it. Run `./scripts/lan.sh --disable` before changing the LAN address or to turn off Wi-Fi access.

Run `python3 tests/lan.py` on the Spark to verify TLS, authorization, subnet and origin checks. With Playwright and NSS `certutil` installed, `.runtime/browser/bin/python tests/browser.py --lan --call` uses an isolated browser trust store and a simulated microphone.

## Localhost and SSH access

Open [Fish Voice](http://127.0.0.1:8787/) on the Spark. From another computer, run this there and keep the terminal open. Replace the SSH target if you use a different alias.

```bash
ssh -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8787:127.0.0.1:8787 USER@SPARK_HOST
```

Open the same localhost URL on that computer, press **Start call**, and grant microphone permission. Speak first and pause after a sentence. **Stop reply** cancels a pending or playing answer and lets you speak again. **Mute** disables your mic while silence continues to advance the session clock. **End call** releases the mic.

### Try a conversation without a microphone

Choose **Play sample** beside **Start call**. A synthetic caller asks three questions about packing a picnic. The browser plays each question aloud and sends its audio over the same connection as a regular call. The Spark generates each reply live with the selected voice. The microphone stays closed. The next question waits for the answer to finish playing. Choose **Stop sample** to end early or **Play again** to repeat the conversation.

The three caller clips in `web/src/demo` were synthesized locally with Kokoro. Only the caller is prerecorded. Run `.runtime/browser/bin/python tests/browser.py --lan --sample` to test speaker output, live replies, transcript, stop and replay with microphone capture blocked.

### Choose a voice

Open **Settings → Voice** before starting a call. **Adi** is the default when installed. **Marlowe** (American English) and **Tilly** (British English) remain available. Append `?voice=phonon-adi`, `?voice=phonon-marlowe` or `?voice=phonon-tilly` to the page URL to choose a voice directly.

Adi uses a private Phonon speaker file stored on the Spark. To install it on another Spark, run these commands from the repo after setup, substituting the path to your own file. Restart the gateway between calls.

```bash
install -d -m 700 .runtime/models/phonon-custom
install -m 600 /path/to/adi.safetensors .runtime/models/phonon-custom/adi.safetensors
systemctl --user restart fish-voice-gateway
```

The file stays outside Git. If it is absent at startup, the gateway offers Marlowe and Tilly and defaults to Marlowe.

All voices stream 24 kHz audio on the CPU using Gradium’s native [ptts](https://pypi.org/project/ptts/) runtime. Calls share one speech worker. The gateway groups text into phrases to preserve intonation and sends the first audio chunks as they arrive.

**Settings → Enable thinking** gives the model time to reason before it speaks. The switch starts off for voice calls and samples. This browser remembers your choice, and changes during calls apply to the next model request. Typed requests to the chat API use thinking by default. Transcription always runs with thinking off. See [API controls](API.md#thinking-controls).

**Allow voice interruptions** is on by default and respects your saved preference. Use headphones to talk over replies. If speaker echo cuts replies short, turn it off and use **Stop reply**. The browser then sends silence during playback and for about 200 ms afterward. The setting takes effect immediately.

Realtime API clients can set `session.voice` or `session.audio.output.voice` to an installed ID in `session.update`. New sessions and unknown voice names use the default listed by `GET /v1/audio/voices`. Ask for English replies in the instructions.

The transcript shows assistant text, tool activity and the scripted questions in sample calls. Fish listens directly to microphone audio and does not transcribe the live caller. Saving the latest 200 entries in browser storage is optional and off by default. The only browser tool reads the device's local clock. The latency display measures time from turn detection to the first audio packet. The browser holds 100 ms of extra audio to absorb Wi-Fi jitter and discards the queue immediately when you interrupt.

To check playback after a change, run `.runtime/browser/bin/python tests/browser.py --lan --smooth` with the browser test dependencies described above. The test requests a fixed sentence and samples the audio queue every 40 ms for gaps. It reports both the first packet after the server confirms the turn and the estimated delay from the last voiced microphone frame to non-silent worklet output. Run with `--lan --interrupt` to replay the caller during playback. It does not measure acoustic quality at the speakers. Use `--lan --echo` to feed synthetic speaker pickup into the browser microphone and test suppression, or `--lan --stop` to check manual cancellation and preference persistence.

## Service management

```bash
./start.sh         # start missing services and wait for readiness
./status.sh        # systemd state, model readiness and memory
./test.sh          # replay a real recording, save and transcribe the reply
./test.sh --tool   # request a clock lookup using a fixed test result
./test.sh --tool --thinking  # exercise a tool and spoken reply with thinking on
./test.sh --interrupt  # speak over a reply and check cancellation
./stop.sh          # release model memory
```

The launchers use transient systemd user services named `fish-voice-{manager,atd,gateway,lan}`. They do not enable boot startup or change user lingering. Run `./start.sh` again after a reboot or after the user service manager exits. Avoid running other large models alongside this stack. Allow several minutes for initial compilation.

| Port | Service |
|---|---|
| 9443 | Optional LAN-only Caddy HTTPS and WSS with password authentication |
| 8787 | Browser app, health and same-origin Realtime WebSocket |
| 8795 | Same gateway, including the audio API, Realtime WebSocket and loopback metrics |
| 9300 | Fish Realtime1-Mini turn detection |
| 8443 | Authenticated Thinker inference through Keystone, distributed as CapyCTL 0.3.2 |
| 7443 | CapyCTL management |

The gateway uses [Fish Realtime](https://github.com/fishaudio/fish-realtime/tree/062d240559d4446204c5b88ef2ceecc5de17580b/realtime) with 24 kHz mono PCM16 at the browser boundary. Keep the unauthenticated local endpoints bound to loopback. Other local programs can call them. Logs, test recordings, model files and credentials under `.runtime/` are private and excluded from Git. Do not share the directory.

## Private HTTPS on a tailnet

This is optional. The SSH method works independently. [Tailscale Serve](https://tailscale.com/docs/features/tailscale-serve) requires tailnet administrator enablement and permission to configure Serve on the Spark. HTTPS certificate issuance can make the machine's DNS name visible in public certificate transparency logs. The script reserves the default HTTPS port only when there is no existing Serve config. It does not use Funnel.

```bash
./scripts/tailnet.sh
tailscale serve status
```

Use the HTTPS URL shown by Serve from a device signed in as the Spark's owner. The gateway checks the Tailscale login header and hostname. Tagged devices lack that login. To remove this route after enabling it, run `tailscale serve --https=443 off`. Stopping the app leaves the Serve setting in place.

## Rebuild

Target system is Ubuntu 24.04 ARM64 with NVIDIA GB10, driver 580, CUDA 13 toolkit, Python 3.12, Git, CMake, GCC, curl, uv, Hugging Face CLI and a systemd user session. Allow at least 80 GiB of free storage for setup, including package caches. Use `./setup.sh` from a fresh checkout, then `./start.sh`. Setup pins the model revisions, runtime sources and frontend lockfile. It downloads third-party code including model implementation files and compiles llama.cpp locally. Review upstream [Fish Audio licensing](https://github.com/fishaudio/fish-realtime/blob/main/LICENSE) for your use.

Deployment overrides point the manager at the local Thinker directory and MTP drafter. The model files use about 31 GiB. Ubuntu Python headers are unpacked into the project if missing. Build dependencies also use normal per-user package caches.

### Phonon installation and testing

[Gradium Phonon 13.3M EN](https://huggingface.co/gradium/phonon-13.3m-en) uses the [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/) license for noncommercial use. The two unmodified catalog voices come from [Gradium’s Apache-2.0 voice catalog](https://huggingface.co/gradium/phonon-voices). To install on another Spark, accept the model terms on the model page and sign in with `hf auth login` before running `./setup.sh`. Setup verifies the Q8 model and voice file checksums. The gateway requires Phonon and warms both voices before accepting calls.

For an existing setup, run `uv pip install --python .runtime/gateway/bin/python -r scripts/gateway.txt` to update the gateway packages, then `scripts/phonon.sh` to download and verify the files. Rebuild the web UI and restart the idle gateway as described below. The gateway uses local model paths during calls. Check that `./status.sh` reports `"phonon": true`.

```bash
.runtime/browser/bin/python tests/browser.py --lan --smooth
.runtime/browser/bin/python tests/browser.py --lan --thinking
.runtime/browser/bin/python tests/browser.py --lan --sample --phonon-marlowe
.runtime/browser/bin/python tests/browser.py --lan --interrupt --phonon-tilly
```

### Updating the app

For web changes run `(export PATH="$PWD/.runtime/audio/bin:$PATH"; cd web && npm ci && npm run build)` and refresh. After editing the Python gateway restart it with `systemctl --user restart fish-voice-gateway` when calls are idle. When upgrading to Bearer API support, restart the gateway first and then the active LAN proxy with `systemctl --user restart fish-voice-lan`. Check `.runtime/logs/{manager,atd,gateway,lan}.log` for failures.

Optional browser smoke tests use Playwright and a simulated microphone.

```bash
uv venv .runtime/browser --python 3.12
uv pip install --python .runtime/browser/bin/python playwright
PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers" .runtime/browser/bin/playwright install chromium --only-shell
.runtime/browser/bin/python tests/browser.py --call
```
