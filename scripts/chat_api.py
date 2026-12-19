"""Authenticated OpenAI text completions through the gateway's configured Thinker."""

import asyncio
import json
from time import monotonic

import aiohttp
from aiohttp import web
from audio_api import Invalid, error
from fish_duplex import server
from telemetry import METRICS

OPTIONS = {
    "model",
    "messages",
    "stream",
    "stream_options",
    "temperature",
    "top_p",
    "stop",
    "max_tokens",
    "max_completion_tokens",
    "frequency_penalty",
    "presence_penalty",
    "seed",
    "tools",
    "tool_choice",
    "parallel_tool_calls",
    "response_format",
    "chat_template_kwargs",
    "n",
}


def validate(body, model):
    if not isinstance(body, dict) or body.get("model") != model:
        raise Invalid(f"Use {model}.", "model")
    if body.keys() - OPTIONS:
        raise Invalid("Unsupported chat option.")
    if type(body.get("stream", False)) is not bool:
        raise Invalid("Expected a boolean.", "stream")
    if body.get("n", 1) != 1:
        raise Invalid("Only one answer per request is supported.", "n")
    # Allow only the thinking switch through to the model's chat template.
    template = body.get("chat_template_kwargs", {})
    if not isinstance(template, dict) or template.keys() - {"enable_thinking"}:
        raise Invalid("Only enable_thinking is supported.", "chat_template_kwargs")
    thinking = template.get("enable_thinking", True)
    if type(thinking) is not bool:
        raise Invalid("Expected a boolean.", "chat_template_kwargs.enable_thinking")
    body["chat_template_kwargs"] = {"enable_thinking": thinking}
    if "max_completion_tokens" in body:
        if "max_tokens" in body:
            raise Invalid("Specify only one token limit.", "max_completion_tokens")
        body["max_tokens"] = body.pop("max_completion_tokens")
    limit = body.setdefault("max_tokens", 4096)
    if type(limit) is not int or not 1 <= limit <= 8192:
        raise Invalid("Use a token limit of 1 to 8192.", "max_tokens")
    messages = body.get("messages")
    if not isinstance(messages, list) or not messages:
        raise Invalid("Send a nonempty list of messages.", "messages")
    for msg in messages:
        if not isinstance(msg, dict) or msg.get("role") not in (
            "system",
            "developer",
            "user",
            "assistant",
            "tool",
        ):
            raise Invalid("Invalid message role.", "messages")
        # Clients may replay the previous assistant message verbatim after a tool call.
        # Keep prior reasoning out of subsequent prompts.
        if msg["role"] == "assistant":
            for key in ("reasoning_content", "reasoning"):
                value = msg.pop(key, None)
                if value is not None and not isinstance(value, str):
                    raise Invalid("Expected assistant reasoning to be a string or null.", "messages")
        if msg.keys() - {"role", "content", "name", "tool_call_id", "tool_calls"}:
            raise Invalid("Unsupported message field.", "messages")
        content = msg.get("content")
        if (
            isinstance(content, list)
            and content
            and all(
                isinstance(p, dict) and p.get("type") == "text" and isinstance(p.get("text"), str)
                for p in content
            )
        ):
            msg["content"] = "".join(p["text"] for p in content)
        elif not isinstance(content, str) and not (
            content is None and msg["role"] == "assistant" and msg.get("tool_calls")
        ):
            raise Invalid("Chat accepts text messages and function calls.", "messages")
    tools = body.get("tools", [])
    if not isinstance(tools, list) or any(
        not isinstance(t, dict) or t.get("type") != "function" or not isinstance(t.get("function"), dict)
        for t in tools
    ):
        raise Invalid("Only function tools are supported.", "tools")
    return body


async def completions(request):
    metrics = request.app[METRICS]
    if metrics.running["chat"] >= 3:
        metrics.results["chat", "rejected"] += 1
        return error("Chat is busy. Retry shortly.", 429)
    started = metrics.start("chat")
    outcome = "failed"
    response = None
    try:
        if request.content_type != "application/json":
            raise Invalid("Send a JSON object.")
        try:
            data = await asyncio.wait_for(request.json(), timeout=15)
        except (ValueError, LookupError, RecursionError):
            raise Invalid("Malformed JSON.") from None
        body = validate(data, request.app[server.ARGS].thinker_model)
        thinker = request.app[server.THINKER]
        # No caller headers, query string, redirects or model selection reach the manager.
        async with request.app[server.HTTP].post(
            thinker.url,
            headers=thinker.headers,
            json=body,
            allow_redirects=False,
            timeout=aiohttp.ClientTimeout(total=180, sock_connect=5, sock_read=120),
        ) as upstream:
            if upstream.status == 429:
                outcome = "rejected"
                return error("Thinker is busy. Retry shortly.", 429)
            if upstream.status in (400, 413, 422):
                raise Invalid(
                    "Thinker rejected the request. Check the message format and context length.",
                    status=upstream.status,
                )
            if upstream.status != 200:
                return error("Thinker is unavailable.", 503)
            if not body.get("stream"):
                reply = await upstream.json()
                if not isinstance(reply, dict) or not isinstance(reply.get("choices"), list):
                    return error("Invalid Thinker response.", 502)
                outcome = "completed"
                return web.json_response(reply)
            if upstream.content_type != "text/event-stream":
                return error("Expected a streaming Thinker response.", 502)
            response = web.StreamResponse(
                headers={
                    "Content-Type": "text/event-stream",
                    "Cache-Control": "no-store",
                    "X-Content-Type-Options": "nosniff",
                }
            )
            await response.prepare(request)
            first = True
            async for line in upstream.content:
                if not line.startswith(b"data:"):
                    continue
                payload = line[5:].strip()
                if payload == b"[DONE]":
                    await response.write(b"data: [DONE]\n\n")
                    outcome = "completed"
                    return response
                if not isinstance(json.loads(payload).get("choices"), list):
                    break
                if first:
                    metrics.first["chat"].add(monotonic() - started)
                    first = False
                await response.write(b"data: " + payload + b"\n\n")
            raise ValueError("Incomplete stream")
    except Invalid as exc:
        outcome = "rejected"
        return error(str(exc), exc.status, exc.param)
    except web.HTTPRequestEntityTooLarge:
        outcome = "rejected"
        return error("Chat request exceeds 1 MiB.", 413)
    except (ConnectionResetError, asyncio.CancelledError):
        outcome = "cancelled"
        raise
    except (aiohttp.ClientError, TimeoutError, ValueError, AttributeError, RecursionError):
        if response is None or not response.prepared:
            return error("Chat completion failed.", 503)
        await response.write(
            b'data: {"error":{"type":"server_error","message":"Chat stream interrupted."}}\n\n'
        )
        return response
    finally:
        metrics.finish("chat", started, outcome)
