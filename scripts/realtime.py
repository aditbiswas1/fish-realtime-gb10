"""Instrument Fish Realtime and optionally transcribe committed input in parallel."""
import asyncio
from time import monotonic

from audio_api import ASR, transcribe
from media import MAX_SECONDS
from phonon import VoiceSession


class ApiSession(VoiceSession):
    def __init__(self, *args, metrics, transcriber, thinking_engine, **kwargs):
        super().__init__(*args, **kwargs)
        self.metrics, self.transcriber = metrics, transcriber
        self.engines = {False: self.thinker, True: thinking_engine}
        self.transcription = None
        self.pending = set()
        self.started = self.input_start = None
        self.first_audio = False

    def _configure(self, config):
        thinking = config.get("enable_thinking", self.thinker.think)
        if type(thinking) is not bool:
            raise ValueError("session.enable_thinking must be a boolean")
        audio = (config.get("audio") or {}).get("input") or {}
        setting = audio.get("transcription", config.get("input_audio_transcription", self.transcription))
        if setting is not None and (not isinstance(setting, dict) or setting.get("model") not in (ASR, "whisper-1")):
            raise ValueError(f"Use {ASR} for input transcription")
        super()._configure(config)
        self.thinker = self.engines[thinking]
        self.transcription = setting

    def _view(self):
        view = super()._view()
        view["enable_thinking"] = self.thinker.think
        if self.transcription:
            view["audio"]["input"]["transcription"] = self.transcription
        return view

    async def run(self):
        self.metrics.calls += 1
        try:
            await super().run()
        finally:
            self.finish("cancelled")
            for task in self.pending:
                task.cancel()
            await asyncio.gather(*self.pending, return_exceptions=True)

    async def transcript(self, item, pcm):
        prefix = "conversation.item.input_audio_transcription."
        try:
            if pcm is None:
                raise ValueError
            text = await transcribe(self.transcriber, pcm, self.wire_in.rate)
        except Exception:
            await self.send(prefix + "failed", item_id=item, content_index=0,
                            error={"type": "server_error", "message": "Unable to transcribe this turn."})
        else:
            await self.send(prefix + "completed", item_id=item, content_index=0, transcript=text)

    def finish(self, result):
        if self.started is not None:
            self.metrics.finish("realtime", self.started, result)
            self.started = None

    async def _stop(self, reason, status="cancelled"):
        await super()._stop(reason, status)
        # A cancellation before response.created has no response.done event.
        if reason in ("client_cancelled", "failed", "stuck"):
            self.finish(status)

    async def _send_audio(self, message, pcm):
        if self.started is not None and not self.first_audio:
            self.metrics.first["realtime"].add(monotonic() - self.started)
            self.first_audio = True
        self.metrics.audio["realtime_output"] += len(pcm) / self.wire_out.rate
        await super()._send_audio(message, pcm)

    async def send(self, kind, **fields):
        if kind == "input_audio_buffer.speech_started":
            self.finish("interrupted")
            self.input_start = self.turn_ms
        elif kind == "input_audio_buffer.speech_stopped":
            if self.transcription and self.input_start is not None:
                end = fields["audio_end_ms"]
                pcm = None
                if end - self.input_start <= MAX_SECONDS * 1000 and len(self.pending) < 2:
                    pcm = self.caller.segment(self.input_start, end)
                task = asyncio.create_task(self.transcript(fields["item_id"], pcm))
                self.pending.add(task)
                task.add_done_callback(self.pending.discard)
            self.started = self.metrics.start("realtime")
            self.first_audio = False
        elif kind == "response.created" and self.started is None:
            self.started = self.metrics.start("realtime")
            self.first_audio = False
        elif kind == "response.done":
            response = fields["response"]
            status = response["status"]
            if (response.get("status_details") or {}).get("reason") == "turn_detected":
                status = "interrupted"
            if status != "completed" or not any(i["type"] == "function_call" for i in response["output"]):
                self.finish(status)
        await super().send(kind, **fields)
