"""Local, streaming Gradium Phonon 13.3M English speech."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re

import numpy as np
import soxr
from fish_duplex import session
from fish_duplex.audio import to_int16
from fish_duplex.chunker import Chunker, words

MODELS = Path(__file__).resolve().parents[1] / ".runtime/models"
CATALOG = MODELS / "phonon-catalog/voices"
ADI = MODELS / "phonon-custom/adi.safetensors"
VOICES = {
    "phonon-marlowe": CATALOG / "Bla6SbVMczYnOhfK.safetensors",
    "phonon-tilly": CATALOG / "4rdlkbxRv4m3UQTW.safetensors",
}
if ADI.is_file():
    VOICES = {"phonon-adi": ADI, **VOICES}
DEFAULT_VOICE = next(iter(VOICES))


class VoiceSession(session.Session):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.voice = DEFAULT_VOICE

    def _configure(self, config):
        previous = self.voice
        super()._configure(config)
        voice = ((config.get("audio") or {}).get("output") or {}).get("voice") or config.get("voice")
        # Fish accepts arbitrary reference IDs. Only expose installed local voices.
        if voice is None:
            self.voice = previous
        else:
            self.voice = voice if isinstance(voice, str) and voice in VOICES else DEFAULT_VOICE


class PhraseChunker(Chunker):
    def _cut(self):
        # Keep normal sentences intact for intonation. Bound longer runs at
        # whitespace so the first phrase can play while the next is written.
        end = super()._cut()
        for match in re.finditer(r"\s+", self.buffer):
            if end and match.end() >= end:
                break
            prefix = self.buffer[:match.start()]
            count = words(prefix)
            if (count >= 9 and prefix.endswith((",", ";", ":"))) or count >= 18:
                return match.end()
        return end


class Phonon:
    def __init__(self):
        import ptts

        # Resolve every voice locally. No Hub queries or user-supplied file paths during calls.
        self.tts = ptts.TTS(str(MODELS / "phonon-native-13.3m-en"), lang="en", quant="q8")
        for voice, path in VOICES.items():
            self.tts.add_voice(voice, str(path))
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="phonon")
        self.lock = asyncio.Lock()
        self.ready = False

    async def warmup(self):
        for voice in VOICES:
            samples = 0
            async for block in self.stream("Ready.", 24000, voice):
                samples += len(block)
            if not samples:
                raise RuntimeError(f"No audio from {voice}")
        self.ready = True

    def close(self):
        self.ready = False
        self.worker.shutdown(wait=False, cancel_futures=True)

    def _blocks(self, text, voice, rate):
        source = self.tts.sample_rate
        resampler = None if rate == source else soxr.ResampleStream(source, rate, 1, dtype="float32")
        with self.tts.stream(text, voice=voice) as audio:
            for block in audio:
                if not np.isfinite(block).all():
                    raise RuntimeError("Invalid Phonon audio")
                if resampler is not None:
                    block = resampler.resample_chunk(block)
                if len(block):
                    yield to_int16(block)
        if resampler is not None:
            tail = resampler.resample_chunk(np.empty(0, dtype=np.float32), last=True)
            if len(tail):
                yield to_int16(tail)

    async def stream(self, text, rate, voice):
        loop = asyncio.get_running_loop()
        async with self.lock:
            blocks = self._blocks(text, voice, rate)
            try:
                while (pcm := await loop.run_in_executor(self.worker, next, blocks, None)) is not None:
                    yield pcm
            finally:
                # Close the native stream on the same worker, after any in-flight
                # next() call, so a spoken interruption cannot orphan generation.
                await loop.run_in_executor(self.worker, blocks.close)
