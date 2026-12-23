"""Server-side API-key check (ASGI middleware). Agent Card stays public."""
from __future__ import annotations

import hmac
import json

from a2a.utils.constants import AGENT_CARD_WELL_KNOWN_PATH

PUBLIC_PATHS = {AGENT_CARD_WELL_KNOWN_PATH}


class ApiKeyMiddleware:
    def __init__(self, app, header: str, secret: str):
        self.app = app
        self.header = header.lower().encode()
        self.secret = secret.encode()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["path"] in PUBLIC_PATHS:
            return await self.app(scope, receive, send)
        supplied = dict(scope["headers"]).get(self.header, b"")
        if hmac.compare_digest(supplied, self.secret):
            return await self.app(scope, receive, send)
        body = json.dumps({"error": "unauthorized", "detail": "missing or invalid API key"}).encode()
        await send({"type": "http.response.start", "status": 401,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
