"""Bounded local audio conversion for the HTTP speech endpoints."""
from fractions import Fraction
import io
import wave

import av
import numpy as np

RATE = 24000
MAX_SECONDS = 60


def decode(data):
    # Force a single audio container. Never let FFmpeg auto-open playlists or URLs.
    if data.startswith(b"RIFF") and data[8:12] == b"WAVE":
        fmt = "wav"
    elif data.startswith(b"\x1a\x45\xdf\xa3"):
        fmt = "matroska"
    elif data[4:8] == b"ftyp":
        fmt = "mov"
    elif data.startswith(b"fLaC"):
        fmt = "flac"
    elif data.startswith(b"OggS"):
        fmt = "ogg"
    elif data.startswith(b"ID3") or (len(data) >= 2 and data[0] == 255 and data[1] >= 224):
        fmt = "mp3"
    else:
        raise ValueError("Unsupported recording")
    samples, blocks = 0, []
    resample = av.AudioResampler(format="s16", layout="mono", rate=16000)
    with av.open(io.BytesIO(data), format=fmt, options={"protocol_whitelist": "none"}) as source:
        if not source.streams.audio:
            raise ValueError("Missing audio")
        for packet in source.demux(source.streams.audio[0]):
            for frame in packet.decode():
                for converted in resample.resample(frame):
                    samples += converted.samples
                    if samples > 16000 * MAX_SECONDS:
                        raise OverflowError
                    blocks.append(converted.to_ndarray().ravel())
        blocks.extend(frame.to_ndarray().ravel() for frame in resample.resample(None))
    if not blocks:
        raise ValueError("Empty recording")
    pcm = np.concatenate(blocks)
    if len(pcm) > 16000 * MAX_SECONDS:
        raise OverflowError
    return pcm


def wav_bytes(data):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setparams((1, 2, RATE, 0, "NONE", "NONE"))
        wav.writeframes(data)
    return buffer.getvalue()


class Encoder:
    """One continuous tempo filter and encoder per request, including across phrases."""
    def __init__(self, fmt, speed):
        self.samples = 0
        self.graph = None
        self.codec = None
        if speed != 1:
            graph = self.graph = av.filter.Graph()
            tail = graph.add_abuffer(sample_rate=RATE, format="s16", layout="mono",
                                      time_base=Fraction(1, RATE))
            # Keep each atempo filter between 0.5 and 2 to avoid dropping samples.
            steps = 1 if 0.5 <= speed <= 2 else 2
            for _ in range(steps):
                stage = graph.add("atempo", str(speed ** (1 / steps)))
                tail.link_to(stage)
                tail = stage
            tail.link_to(graph.add("abuffersink"))
            graph.configure()
        if fmt == "mp3":
            mp3 = self.codec = av.CodecContext.create("mp3", "w")
            mp3.sample_rate, mp3.layout, mp3.format, mp3.bit_rate = RATE, "mono", "s16p", 96000

    def frames(self, block):
        frame = None
        if block is not None:
            frame = av.AudioFrame.from_ndarray(block.reshape(1, -1), format="s16", layout="mono")
            frame.sample_rate = RATE
        if self.graph is None:
            if frame is not None:
                yield frame
            return
        self.graph.push(frame)
        while True:
            try:
                yield self.graph.pull()
            except (BlockingIOError, EOFError):
                return

    def encode(self, block):
        if not self.codec and not self.graph:
            if block is None:
                return b""
            self.samples += len(block)
            return block.astype("<i2", copy=False).tobytes()
        out = bytearray()
        for frame in self.frames(block):
            self.samples += frame.samples
            if self.codec:
                for packet in self.codec.encode(frame):
                    out.extend(bytes(packet))
            else:
                out.extend(frame.to_ndarray().astype("<i2", copy=False).tobytes())
        if block is None and self.codec:
            for packet in self.codec.encode(None):
                out.extend(bytes(packet))
        return bytes(out)
