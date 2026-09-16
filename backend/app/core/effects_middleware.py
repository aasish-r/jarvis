"""Pure-ASGI middleware that publishes request-scoped data effects.

Injects ``X-Data-Effects`` on successful, non-streaming responses from the
collector in :mod:`app.core.effects`. Implemented as a pure ASGI middleware
rather than ``BaseHTTPMiddleware`` on purpose: the latter runs the downstream app
in a separate task, so contextvars set inside handlers are not visible here.

Streaming responses are skipped — the response line is already sent before a
turn's effects are known, so ``/turn`` drains the collector itself and emits a
``data_changed`` event instead.
"""

from __future__ import annotations

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.effects import begin_effects, drain_effects

EFFECTS_HEADER = "x-data-effects"


class EffectsMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        begin_effects()
        is_stream = False

        async def send_wrapper(message: Message) -> None:
            nonlocal is_stream
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                is_stream = headers.get("content-type", "").startswith("text/event-stream")
                status = message["status"]
                if not is_stream and 200 <= status < 300:
                    effects = drain_effects()
                    if effects:
                        headers.append(EFFECTS_HEADER, ",".join(effects))
            await send(message)

        await self.app(scope, receive, send_wrapper)
