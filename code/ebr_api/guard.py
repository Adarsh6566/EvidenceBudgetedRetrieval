"""Request guard for a local-only service: Host allow-list, Origin allow-list and a request body size limit (pure ASGI, no extra dependency).

* Host: only loopback names are served. Without this a web page on another domain whose DNS is re-pointed at 127.0.0.1 ("DNS rebinding")
  becomes same-origin with the API and can read and change everything.
* Origin: browsers attach ``Origin`` to cross-site requests. Any request carrying an Origin outside the allow-list (by default only the
  UI's own dev server) is refused, so another web page cannot drive the API from the user's browser. Requests without an Origin (curl,
  scripts, same-origin GETs) are unaffected. There is deliberately NO CORS middleware: nothing outside the allow-list can read a response.
* Unsafe methods (POST, PUT, PATCH, DELETE) must carry an allow-listed ``Origin`` when ``require_origin_on_unsafe`` is on (accounts are in use): a browser always sends it on such
  requests, so a request without one is not from this application's page, and cookie-authenticated cross-site requests are refused (this is the CSRF defence, with SameSite=Lax cookies).
* Body: requests larger than ``max_body_bytes`` are refused with 413 before they are buffered (checked on Content-Length and while streaming).
"""

from __future__ import annotations

import json
from typing import Iterable

__all__ = ["Guard", "DEFAULT_HOSTS", "DEFAULT_ORIGINS", "DEFAULT_MAX_BODY", "UNSAFE_METHODS"]

DEFAULT_HOSTS = ("127.0.0.1", "localhost", "[::1]")
DEFAULT_ORIGINS = ("http://127.0.0.1:5173", "http://localhost:5173")
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
DEFAULT_MAX_BODY = 2_000_000  # 200,000 characters can need 6 bytes each as JSON escapes, plus overhead


def _host_name(value: str) -> str:
    value = value.strip().lower()
    if value.startswith("["):
        return value[: value.find("]") + 1] if "]" in value else value
    return value.rsplit(":", 1)[0] if ":" in value else value


class Guard:
    def __init__(self, app, *, hosts: Iterable[str] = DEFAULT_HOSTS, origins: Iterable[str] = DEFAULT_ORIGINS, max_body_bytes: int = DEFAULT_MAX_BODY,
                 require_origin_on_unsafe: bool = False) -> None:
        self.app = app
        self.require_origin = require_origin_on_unsafe
        self.hosts = frozenset(h.lower() for h in hosts)
        self.origins = frozenset(o.rstrip("/").lower() for o in origins)
        self.max_body = max_body_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        if _host_name(headers.get("host", "")) not in self.hosts:
            await self._refuse(send, 421, "host_not_allowed", "This service answers only on loopback addresses.")
            return
        origin = headers.get("origin")
        if origin is not None and origin.rstrip("/").lower() not in self.origins:
            await self._refuse(send, 403, "origin_not_allowed", "Requests from this web origin are not allowed.")
            return
        if origin is None and self.require_origin and scope.get("method", "GET").upper() in UNSAFE_METHODS:
            await self._refuse(send, 403, "origin_required", "This request must come from the application's own page (it carries no Origin).")
            return
        declared = headers.get("content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.max_body:
            await self._refuse(send, 413, "request_too_large", f"The request body is larger than {self.max_body} bytes.")
            return
        seen = 0
        refused = False

        async def counted():
            nonlocal seen, refused
            message = await receive()
            if message["type"] == "http.request" and not refused:
                seen += len(message.get("body", b""))
                if seen > self.max_body:
                    # Answer 413 right here: the framework would turn an exception raised while reading the body into a generic 400.
                    refused = True
                    await self._refuse(send, 413, "request_too_large", f"The request body is larger than {self.max_body} bytes.")
                    return {"type": "http.disconnect"}
            return message

        async def tracked(message):
            if not refused:  # after the 413 the application's own (error) response is dropped
                await send(message)

        await self.app(scope, counted, tracked)

    @staticmethod
    async def _refuse(send, status: int, code: str, message: str) -> None:
        body = json.dumps({"detail": {"code": code, "message": message}}).encode("utf-8")
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})
