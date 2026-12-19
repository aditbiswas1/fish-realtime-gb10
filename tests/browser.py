"""Run with the optional Playwright environment, against the running gateway."""
import os
from pathlib import Path
import sys
import shutil
import subprocess
from tempfile import TemporaryDirectory
from playwright.sync_api import sync_playwright

R = Path(__file__).resolve().parents[1] / ".runtime"
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(R / "browsers")
with TemporaryDirectory(dir=R) as home, sync_playwright() as pw:
    options = {}
    environment = os.environ.copy()
    url = "http://127.0.0.1:8787/"
    if "--lan" in sys.argv:
        lan = R / "lan"
        url = "https://" + (lan / "address").read_text().strip() + ":9443/"
        options["http_credentials"] = {"username":"fish", "password":(lan / "password").read_text().strip(),
                                       "origin":url.rstrip("/")}
        # Install the test CA only for this browser. Keep TLS validation enabled.
        environment["HOME"] = home
        db = Path(home) / ".pki/nssdb"
        db.mkdir(parents=True)
        util = shutil.which("certutil") or str(lan / "browser-tools/usr/bin/certutil")
        subprocess.run([util,"-N","--empty-password","-d","sql:"+str(db)],check=True)
        subprocess.run([util,"-A","-d","sql:"+str(db),"-n","Fish Voice","-t","C,,",
                        "-i",str(lan / "fish-voice-ca.crt")],check=True)
    browser = pw.chromium.launch(env=environment, args=[
        "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
        "--use-file-for-fake-audio-capture=" + str(R / "models/atd/examples/sample_speech.wav") + "%noloop",
        "--autoplay-policy=no-user-gesture-required",
    ])
    phonon = next((v[2:] for v in sys.argv if v in ("--phonon-adi","--phonon-marlowe","--phonon-tilly")),None)
    sample = "--sample" in sys.argv
    if sample and phonon:
        url += "?voice=" + phonon
    page = browser.new_page(viewport={"width": 1360, "height": 860}, permissions=[] if sample else ["microphone"], **options)
    if sample:
        page.add_init_script("""
          window.micRequests = window.responses = window.heardCaller = window.heardFish = 0
          navigator.mediaDevices.getUserMedia = async () => {
            window.micRequests++
            throw new Error("Microphone unavailable")
          }
          window.AudioWorkletNode = class extends window.AudioWorkletNode {
            constructor(...args) {
              super(...args)
              this.port.addEventListener("message", ({data}) => {
                if (data.outputPeak > 0.01) {
                  if (data.callerPlaying) window.heardCaller++
                  if (data.playing) window.heardFish++
                }
              })
            }
          }
          window.WebSocket = class extends window.WebSocket {
            constructor(...args) {
              super(...args)
              this.addEventListener("message", ({data}) => {
                const {type,response} = JSON.parse(data)
                if (type === "response.done" && response.status === "completed") window.responses++
              })
            }
          }
        """)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda msg: print(msg.type, msg.text[:220]) if msg.type == "error" else None)
    thinking = "--thinking" in sys.argv
    stop = "--stop" in sys.argv
    echo = "--echo" in sys.argv
    interrupt = "--interrupt" in sys.argv
    smooth = "--smooth" in sys.argv or echo or stop or interrupt or thinking
    if smooth:
        # The real microphone worklet reports queue status every 40 ms.
        # Track an empty queue followed by more samples within a single sentence.
        page.add_init_script("""
          window.depth = []
          window.echoSamples = window.leaked = window.interruptions = 0
          window.echo = []
          window.micFrames = []
          const Socket = window.WebSocket
          window.WebSocket = class extends Socket {
            constructor(...args) {
              super(...args)
              this.addEventListener("message", event => {
                const {type,delta,response,session} = JSON.parse(event.data)
                if (type === "session.updated") window.thinking = session.enable_thinking
                if (type === "response.done" && response.status === "cancelled") window.cancelled = true
                if (type === "input_audio_buffer.speech_started" && window.firstPacket)
                  window.interruptions++
                if (type === "response.output_audio.delta" && window.simulateEcho) {
                  const pcm = new Int16Array(Uint8Array.from(atob(delta), s=>s.charCodeAt(0)).buffer)
                  for (const x of pcm) window.echo.push(Math.round(x * 0.25))
                }
                if (type === "input_audio_buffer.speech_stopped") window.turnEnd = performance.now()
                if (type === "response.output_audio.delta" && !window.firstPacket)
                  window.firstPacket = performance.now()
              })
            }
            send(message) {
              const e = JSON.parse(message)
              if (e.type === "response.cancel") window.stopped = true
              if (window.injecting && e.type === "input_audio_buffer.append" &&
                  /[^\\x00]/.test(atob(e.audio))) window.leaked++
              super.send(message)
            }
          }
          const Worklet = window.AudioWorkletNode
          window.AudioWorkletNode = class extends Worklet {
            constructor(...args) {
              super(...args)
              this.port.addEventListener('message', ({data}) => {
                if (!data.pcm) return
                window.depth.push(data.playing)
                if (data.outputPeak > 0.01 && !window.audible) window.audible = performance.now()
                if (!window.firstPacket && data.pcm.some(x=>Math.abs(x)>400)) window.lastMic = performance.now()
                if (window.interruptTest) {
                  if (!window.firstPacket) window.micFrames.push(data.pcm.slice())
                  else if (window.audible && window.micFrames.length) data.pcm.set(window.micFrames.shift())
                }
                window.injecting = window.simulateEcho && data.playing && window.echo.length > 0
                if (window.injecting) {
                  const part = window.echo.splice(0, data.pcm.length)
                  data.pcm.set(part)
                  window.echoSamples += part.length
                }
              })
            }
          }
        """)
        if interrupt:
            page.add_init_script("window.interruptTest = true")
        if echo:
            page.add_init_script("window.simulateEcho = true")
    page.goto(url, wait_until="networkidle")
    assert page.evaluate("isSecureContext && !!navigator.mediaDevices")
    assert page.title() == "Fish Voice"
    for mode, width, height in [("large",1360,860), ("phone",390,844)]:
        page.set_viewport_size({"width":width,"height":height})
        page.wait_for_timeout(320)
        page.screenshot(path=R / (mode+".png"))
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.get_by_label("Settings", exact=True).click()
        assert page.locator("dialog").is_visible()
        options = page.locator("select").nth(1).locator("option")
        voices = ["phonon-marlowe", "phonon-tilly"]
        if (R / "models/phonon-custom/adi.safetensors").is_file():
            voices.insert(0, "phonon-adi")
        assert options.evaluate_all("opts => opts.map(o=>o.value)") == voices
        assert page.locator("select").nth(1).input_value() == (phonon if sample and phonon else voices[0])
        assert page.locator('input[type="file"]').count() == 0
        page.keyboard.press("Escape")
        page.get_by_label("Transcript", exact=True).click()
        page.get_by_label("Close", exact=True).click()
    if sample:
        if phonon:
            assert page.locator("footer button").first.inner_text().startswith("Phonon")
        page.get_by_text("Play sample",exact=True).click()
        page.get_by_text("Sample caller",exact=True).wait_for(timeout=10000)
        page.wait_for_function("window.heardCaller > 4")
        page.get_by_text("Stop sample",exact=True).click()
        page.get_by_text("Play sample",exact=True).click()
        for i in range(1,4):
            page.get_by_text(f"Turn {i} of 3",exact=False).wait_for(timeout=90000)
            page.get_by_text("Speaking",exact=True).wait_for(timeout=90000)
            print("Turn", i, page.locator(".captions").inner_text())
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            if i==1: page.screenshot(path=R/"sample-live.png")
        page.get_by_text("Sample complete",exact=True).wait_for(timeout=90000)
        metrics=page.evaluate("[micRequests,responses,heardCaller,heardFish]")
        print("Mic requests, replies, caller and assistant audio frames", metrics)
        assert metrics[:2]==[0,3] and min(metrics[2:])>60
        page.get_by_label("Transcript",exact=True).click()
        entries=page.locator(".entry").all_inner_texts()
        assert sum("Sample caller" in line for line in entries)==3
        assert sum(line.startswith("Fish") for line in entries)==3,entries
        print("Transcript",entries)
        page.get_by_label("Close",exact=True).click()
        page.get_by_text("Play again",exact=True).click()
        page.get_by_text("Sample caller",exact=True).wait_for(timeout=10000)
        page.get_by_text("Stop sample",exact=True).click()
        assert page.evaluate("window.micRequests")==0
        browser.close()
        assert not errors,errors
        print("Sample conversation passed.")
        sys.exit(0)
    page.get_by_label("Settings",exact=True).click()
    reasoning = page.get_by_label("Enable thinking", exact=True)
    assert not reasoning.is_checked()
    if thinking:
        reasoning.check()
        page.reload(wait_until="networkidle")
        page.get_by_label("Settings", exact=True).click()
        assert reasoning.is_checked()
    if phonon:
        page.locator("select").nth(1).select_option(phonon)
        print("Testing",phonon)
    toggle = page.get_by_label("Allow voice interruptions",exact=True)
    assert toggle.is_checked()
    if echo or stop:
        toggle.uncheck()
    if smooth:
        page.locator("label textarea").fill(
            "This is a voice playback test. Ignore the recording and say exactly this one sentence in English: "
            "Let's check your audio together, so you can hear every word clearly.")
    page.get_by_text("Done",exact=True).click()
    if "--call" in sys.argv or smooth:
        page.get_by_text("Start call",exact=True).click()
        page.get_by_text("Listening",exact=True).wait_for(timeout=15000)
        if smooth:
            assert page.evaluate("window.thinking") is thinking
        page.get_by_text("Hearing you",exact=True).wait_for(timeout=20000)
        page.get_by_text("Speaking",exact=True).wait_for(timeout=60000)
        print("Live reply:",page.locator(".captions").inner_text()[:260])
        if interrupt:
            page.wait_for_function("window.cancelled && window.interruptions > 0", timeout=5000)
            page.wait_for_timeout(300)
            assert page.evaluate("!window.depth.slice(-4).some(Boolean)")
            print("Spoken interruption cancelled the reply and cleared the playback queue.")
        elif stop:
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            page.get_by_text("Stop reply",exact=True).click()
            page.get_by_text("Listening",exact=True).wait_for(timeout=2000)
            page.wait_for_timeout(480)
            assert page.evaluate("window.stopped && !window.depth.slice(-6).some(Boolean)")
            print("Manual stop cancelled synthesis and cleared the playback queue.")
        elif smooth:
            page.wait_for_function("window.interruptions || document.querySelector('h1').innerText === 'Listening'", timeout=60000)
            if echo:
                injected, leaked, interruptions = page.evaluate("[echoSamples, leaked, interruptions]")
                print(f"Echo samples {injected}, leaked frames {leaked}, false interruptions {interruptions}")
                assert injected > 12000 and leaked == 0 and interruptions == 0
            page.wait_for_timeout(240)
            latency = page.evaluate("window.firstPacket - window.turnEnd")
            print(f"End of turn to first audio packet {latency:.0f} ms")
            delay = page.evaluate("window.audible - window.lastMic")
            print(f"Last voiced mic frame to first non-silent output {delay:.0f} ms")
            assert delay > 0
            frames = page.evaluate("window.depth")
            assert sum(frames)>20, "No sustained browser audio"
            active = frames[frames.index(True):len(frames)-frames[::-1].index(True)]
            print(f"Playback span {len(active)*40} ms, empty queue {active.count(False)*40} ms")
            assert all(active), "Playback ran out of audio mid-sentence"
        page.get_by_label("Mute",exact=True).click()
        if thinking:
            page.get_by_label("Settings", exact=True).click()
            reasoning.uncheck()
            page.wait_for_function("window.thinking === false", timeout=4000)
            page.get_by_text("Done", exact=True).click()
            print("Thinking opted in, persisted, then disabled during a live call.")
        page.get_by_label("Unmute",exact=True).click()
        page.get_by_text("End call",exact=True).click()
        page.get_by_text("Start call",exact=True).wait_for()
    if stop:
        page.get_by_label("Settings",exact=True).click()
        toggle = page.get_by_label("Allow voice interruptions",exact=True)
        assert not toggle.is_checked()
        toggle.check()
        page.reload(wait_until="networkidle")
        page.get_by_label("Settings",exact=True).click()
        assert toggle.is_checked()
        print("Voice interruption preference persisted across reload.")
    browser.close()
    assert not errors, errors
    print("Browser checks passed.")
