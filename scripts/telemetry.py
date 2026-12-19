"""Process-local Prometheus counters. Labels are fixed, never client supplied."""
from collections import Counter
from time import monotonic

from aiohttp import web
from fish_duplex import server

METRICS = web.AppKey("metrics", object)
BOUNDS = (.05, .1, .2, .3, .4, .5, .75, 1, 1.5, 2, 3, 5, 8, 12, 20, 30, 60, 120, 300)


class Histogram:
    def __init__(self):
        self.sum = self.count = 0
        self.buckets = Counter()

    def add(self, seconds):
        self.sum += seconds
        self.count += 1
        for upper in BOUNDS:
            if seconds <= upper:
                self.buckets[upper] += 1

    def lines(self, name):
        yield f"# TYPE {name} histogram"
        for upper in BOUNDS:
            yield f'{name}_bucket{{le="{upper}"}} {self.buckets[upper]}'
        yield f'{name}_bucket{{le="+Inf"}} {self.count}'
        yield f"{name}_sum {self.sum:.6f}"
        yield f"{name}_count {self.count}"


class Metrics:
    def __init__(self):
        self.running = Counter()
        self.calls = 0
        self.results = Counter()
        self.audio = Counter()
        self.first = {op: Histogram() for op in ("speech", "realtime", "chat")}
        self.duration = {op: Histogram() for op in ("speech", "transcription", "realtime", "chat")}
        self.all_completed = Histogram()

    def start(self, op):
        self.running[op] += 1
        return monotonic()

    def finish(self, op, start, result):
        self.running[op] -= 1
        self.results[op, result] += 1
        if result == "completed":
            seconds = monotonic() - start
            self.duration[op].add(seconds)
            self.all_completed.add(seconds)

    def lines(self, sessions, capacity):
        yield "# TYPE fish_voice_calls_total counter"
        yield f"fish_voice_calls_total {self.calls}"
        yield "# TYPE fish_voice_sessions gauge"
        yield f"fish_voice_sessions {sessions}"
        yield "# TYPE fish_voice_capacity gauge"
        yield f"fish_voice_capacity {capacity}"
        yield "# TYPE fish_voice_requests_total counter"
        for op in self.duration:
            for status in ("completed", "failed", "cancelled", "interrupted", "rejected"):
                yield (f'fish_voice_requests_total{{operation="{op}",status="{status}"}} '
                       f'{self.results[op, status]}')
        yield "# TYPE fish_voice_audio_seconds_total counter"
        for name in ("speech_output", "transcription_input", "realtime_output"):
            yield f'fish_voice_audio_seconds_total{{stream="{name}"}} {self.audio[name]:.6f}'
        for op, hist in self.first.items():
            first = "chunk" if op == "chat" else "audio"
            yield from hist.lines(f"fish_voice_{op}_first_{first}_seconds")
        for op, hist in self.duration.items():
            yield from hist.lines(f"fish_voice_{op}_duration_seconds")
        # SparkDash's OpenAI-compatible collector understands these exact series.
        # The real token counters belong to llama.cpp on its own port.
        yield "# TYPE vllm:num_requests_running gauge"
        yield f"vllm:num_requests_running {self.running.total()}"
        yield from self.all_completed.lines("vllm:e2e_request_latency_seconds")


async def expose(request):
    app = request.app
    lines = app[METRICS].lines(len(app[server.SESSIONS]), app[server.ARGS].max_sessions)
    return web.Response(text="\n".join(lines) + "\n",
                        headers={"Content-Type": "text/plain; version=0.0.4; charset=utf-8"})
