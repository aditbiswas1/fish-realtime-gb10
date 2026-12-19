"""Serve Fish's Realtime API and local UI on loopback."""
import asyncio
import json
import logging
import os
from pathlib import Path
import socket

import aiohttp
from aiohttp import web
from fish_duplex import server, session
from fish_duplex.thinker import Thinker
from phonon import Phonon, PhraseChunker, VoiceSession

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
    if request.method == "POST" and origin != expected:
        raise web.HTTPForbidden()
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
    return web.json_response({"atd": ok[0], "thinker": ok[1],
                              "phonon": request.app[server.TTS].ready})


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
            app[server.THINKER] = Thinker(http, args.thinker_url, args.thinker_model,
                                          os.environ.get(args.thinker_key_env), args.temperature,
                                          think=False, server_parses=args.server_parses)
            yield
    finally:
        speech.close()


async def run():
    # Reuse Fish's call handling with a local synthesizer for every session.
    server.Session = VoiceSession
    session.Chunker = PhraseChunker
    app = web.Application(middlewares=[local_access])
    app[server.ARGS] = server.parser().parse_args()
    app[server.SESSIONS] = set()
    app.cleanup_ctx.append(services)
    app.router.add_get("/v1/realtime", server.realtime)
    app.router.add_get("/health", server.health)
    app.router.add_get("/", index)
    app.router.add_get("/api/ready", ready)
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
