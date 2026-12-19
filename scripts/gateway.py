"""Serve Fish's Realtime API and local UI on loopback."""
import asyncio
from functools import partial
import json
import logging
import os
from pathlib import Path
import socket

import aiohttp
from aiohttp import web
from fish_duplex import server, session
from fish_duplex.thinker import Thinker
import audio_api
import chat_api
from api_keys import authorized
from phonon import Phonon, PhraseChunker
from realtime import ApiSession
from telemetry import METRICS, Metrics, expose

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "web/dist"
private = ROOT / ".runtime/config/tailnet.json"


@web.middleware
async def local_access(request, handler):
    host = request.host.lower()
    local = host.split(":")[0] in ("127.0.0.1", "localhost")
    lan = request.transport.get_extra_info("socket").family == socket.AF_UNIX
    if lan:
        address = ROOT / ".runtime/lan/address"
        if not address.exists() or host != address.read_text().strip() + ":9443":
            raise web.HTTPForbidden()
    access = json.loads(private.read_text()) if not (local or lan) and private.exists() else {}
    remote = (host == access.get("host") and
              request.headers.get("Tailscale-User-Login", "") == access.get("user"))
    if not (local or remote or lan) or (local and "Tailscale-User-Login" in request.headers):
        raise web.HTTPForbidden()
    origin = request.headers.get("Origin")
    expected = ("http://" if local else "https://") + host
    if origin and origin != expected:
        raise web.HTTPForbidden()
    name = request.match_info.route.name
    auth = request.headers.get("Authorization", "")
    # Caddy forwards Bearer requests only under /v1/. Its password route strips
    # Authorization. Keep monitoring local and browser calls same-origin.
    if name == "metrics" and (not local or lan or origin):
        raise web.HTTPForbidden()
    api = name in {"models", "speech", "voices", "transcription", "realtime", "chat", "ready"}
    if request.headers.get("X-Fish-API") and not api:
        raise web.HTTPForbidden()
    public = name == "realtime" or (name == "models" and local and not lan and not origin)
    if api and (not public or auth or request.headers.get("X-Fish-API")) and not authorized(auth):
        response = audio_api.error("A valid Fish Voice API key is required.", 401)
    elif name == "realtime" and request.query.get("model", audio_api.REALTIME) != audio_api.REALTIME:
        response = audio_api.error("Unknown realtime model.", 400, "model")
    elif not api and request.method == "POST" and origin != expected:
        raise web.HTTPForbidden()
    else:
        response = await handler(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Cache-Control"] = "no-store"
    return response


async def ready(request):
    async def probe(url, headers=None):
        try:
            async with request.app[server.HTTP].get(url, headers=headers, timeout=2) as r:
                if url.endswith("models"):
                    return r.ok and bool((await r.json()).get("data"))
                return r.ok
        except Exception:
            return False
    ok = await asyncio.gather(
        probe("http://127.0.0.1:9300/health"),
        probe("http://127.0.0.1:8443/v1/models",
              {"Authorization": "Bearer " + os.getenv("THINKER_API_KEY", "")}),
    )
    status = {"atd": ok[0], "thinker": ok[1], "phonon": request.app[server.TTS].ready}
    if request.match_info.route.name == "ready":
        status.update(sessions=len(request.app[server.SESSIONS]),
                      capacity=request.app[server.ARGS].max_sessions)
    return web.json_response(status)


async def index(request):
    return web.FileResponse(DIST / "index.html")


async def services(app):
    args = app[server.ARGS]
    speech = app[server.TTS] = Phonon()
    try:
        await speech.warmup()
        connector = aiohttp.TCPConnector(limit=0, keepalive_timeout=2)
        async with aiohttp.ClientSession(connector=connector) as http:
            app[server.HTTP] = http
            engine = partial(Thinker, http, args.thinker_url, args.thinker_model,
                             os.environ.get(args.thinker_key_env), server_parses=args.server_parses)
            # Both modes share the HTTP pool. Each call selects its own engine.
            app[server.THINKER] = engine(args.temperature, think=False)
            thinking_engine = engine(args.temperature, think=True)
            transcriber = app[audio_api.TRANSCRIBER] = engine(temperature=0, max_tokens=1024, think=False)
            server.Session = partial(ApiSession, metrics=app[METRICS], transcriber=transcriber,
                                     thinking_engine=thinking_engine)
            yield
    finally:
        speech.close()


async def run():
    # Reuse Fish's call handling with a local synthesizer for every session.
    session.Chunker = PhraseChunker
    app = web.Application(middlewares=[local_access])
    app[server.ARGS] = server.parser().parse_args()
    app[server.SESSIONS] = set()
    app[METRICS] = Metrics()
    app.cleanup_ctx.append(services)
    app.router.add_get("/v1/ready", ready, name="ready")
    app.router.add_post("/v1/chat/completions", chat_api.completions, name="chat")
    app.router.add_get("/v1/realtime", server.realtime, name="realtime")
    app.router.add_get("/v1/models", audio_api.models, name="models")
    app.router.add_get("/v1/audio/voices", audio_api.voices, name="voices")
    app.router.add_post("/v1/audio/speech", audio_api.process, name="speech")
    app.router.add_post("/v1/audio/transcriptions", audio_api.process, name="transcription")
    app.router.add_get("/metrics", expose, name="metrics")
    app.router.add_get("/health", server.health)
    app.router.add_get("/", index)
    app.router.add_get("/api/ready", ready)
    app.router.add_get("/api/voices", audio_api.voices)
    app.router.add_static("/assets/", DIST / "assets")
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    try:
        for port in (8787, 8795):
            await web.TCPSite(runner, "127.0.0.1", port).start()
        # Only the project-owned reverse proxy uses this private socket.
        await web.UnixSite(runner, str(ROOT / ".runtime/gateway.sock")).start()
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    logging.basicConfig(level=logging.WARNING)
    asyncio.run(run())
