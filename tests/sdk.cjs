// Official Node client over the LAN, including the PCM event format used by pi-omni.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { createRequire } = require("node:module");
const { resolve } = require("node:path");
const sdk = createRequire(resolve(".runtime/sdk/package.json"));
const { OpenAI } = sdk("openai");
const { OpenAIRealtimeWS } = sdk("openai/realtime/ws");
const read = path => fs.readFileSync(".runtime/" + path, "utf8").trim();
const client = new OpenAI({
  apiKey: read("keys/pi.key"),
  baseURL: "https://" + read("lan/address") + ":9443/v1",
  maxRetries: 0, timeout: 45000,
});
const clip = "web/src/demo/picnic.wav";

async function main() {
  const text = await client.audio.transcriptions.create({
    model: "whisper-1", file: fs.createReadStream(clip)
  });
  assert.match(text.text, /picnic/i);
  const speech = await client.audio.speech.create({
    model: "phonon-13.3m-en", voice: "phonon-marlowe", input: "The picnic is ready.",
    response_format: "pcm", stream_format: "sse"
  });
  assert.match(speech.headers.get("content-type"), /text\/event-stream/);
  const stream = await speech.text();
  const events = stream.trim().split("\n\n").map(entry => {
    const [name, line] = entry.split("\n");
    const data = JSON.parse(line.slice(6));
    assert.equal(name, "event: " + data.type);
    return data;
  });
  assert.equal(events.pop().type, "speech.audio.done");
  assert.ok(events.length > 1 && events.every(e => e.type === "speech.audio.delta" &&
    Buffer.from(e.audio, "base64").length > 0));
  console.log("Transcription and PCM streaming passed,", events.length, "SSE chunks");
  const pcm = fs.readFileSync(clip);
  const voice = new OpenAIRealtimeWS({model: "fish-realtime1-mini"}, client);
  let offset = pcm.indexOf("data") + 8, feed, bytes = 0, transcript = "", finished = false;
  try {
    await new Promise((done, fail) => {
      const timeout = setTimeout(() => fail(Error("Realtime timeout")), 45000);
      timeout.unref();
      const check = () => { if (finished && transcript && bytes > 1000) done(); };
      voice.on("error", err => fail(Error(err.message)));
      voice.on("session.created", () => voice.send({type: "session.update", session: {
        type: "realtime", instructions: "Say only the words, Enjoy your picnic.",
        audio: {input: {transcription: {model: "fish-transcribe"}}, output: {voice: "phonon-tilly"}}
      }}));
      voice.on("session.updated", () => {
        feed = setInterval(() => {
          const block = Buffer.alloc(1920);
          if (offset < pcm.length) pcm.copy(block, 0, offset, offset + 1920);
          offset += 1920;
          voice.send({type: "input_audio_buffer.append", audio: block.toString("base64")});
        }, 40);
      });
      voice.on("conversation.item.input_audio_transcription.completed", event => {
        transcript = event.transcript;
        check();
      });
      voice.on("response.output_audio.delta", event => { bytes += Buffer.from(event.delta, "base64").length; });
      voice.on("response.done", event => {
        if (event.response.status !== "completed") fail(Error("Response failed"));
        finished = true;
        check();
      });
    });
    assert.match(transcript, /picnic/i);
    console.log("Realtime input transcript and audio reply passed,", bytes, "PCM bytes");
  } finally {
    clearInterval(feed);
    voice.close();
  }
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
