"""The ONLY network access of the API layer: a transport for the Ollama provider that can reach exactly one model server and ask it exactly two things.

The research provider (``ebr_live.ollama``) is loopback-only by design and stays untouched. The hosted deployment cannot use it as it is, because the backend runs in a
container and the model server runs outside it. This transport is injected into the provider (``OllamaProvider(..., transport=...)``) and is deliberately narrow:

* ONE destination: a literal IP address (never a name, so nothing is resolved and DNS cannot redirect it) taken from configuration, on the fixed Ollama port 11434. It must be
  loopback, link-local or a private (RFC 1918 / unique-local) address; the unspecified address (0.0.0.0), multicast and every public address are refused at construction.
* TWO requests: ``POST /api/chat`` and ``GET /api/tags``. Any other method or path raises before a socket is opened.
* NO redirects (a 3xx answer is returned to the provider, which treats it as an error), NO proxy (``http.client`` ignores the proxy environment variables), NO other host.
* The peer address of the connection is checked against the configured one before anything is sent; request and response sizes are capped.

In the container deployment the address is that of the ``model-gate`` forwarder on the internal ``model`` network (see compose.model.yaml); the backend has no other route
out of its networks, which the network-isolation tests prove.
"""

from __future__ import annotations

import http.client
import ipaddress
from typing import Optional, Tuple

from ebr.llm.types import ProviderError

__all__ = ["AllowListedTransport", "ModelAddressError", "ALLOWED_REQUESTS", "MODEL_PORT", "MAX_REQUEST_BYTES", "MAX_RESPONSE_BYTES", "check_model_address"]

MODEL_PORT = 11434
ALLOWED_REQUESTS = frozenset({("POST", "/api/chat"), ("GET", "/api/tags")})
MAX_REQUEST_BYTES = 1_000_000
MAX_RESPONSE_BYTES = 8_000_000


class ModelAddressError(ValueError):
    """The configured model address is not acceptable. The message names the rule, never a secret."""


def check_model_address(value: str) -> str:
    """Returns the normalised literal address, or raises ``ModelAddressError``."""
    text = (value or "").strip()
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        raise ModelAddressError("the model address must be a literal IP address, not a name") from None
    if not address.is_loopback and (address.is_unspecified or address.is_multicast or address.is_reserved):  # (240.0.0.0/4 counts as "private" to Python, but it is not a network anyone runs a model on)
        raise ModelAddressError("the model address must not be the unspecified, a multicast or a reserved address")
    if not (address.is_loopback or address.is_link_local or address.is_private):
        raise ModelAddressError("the model address must be loopback, link-local or a private network address, never a public one")
    return str(address)


class AllowListedTransport:
    """``transport(method, path, body, timeout) -> (status, body bytes)``: the signature ``OllamaProvider`` expects."""

    def __init__(self, address: str, port: int = MODEL_PORT) -> None:
        self.address = check_model_address(address)
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ModelAddressError("the model port must be a port number")
        self.port = port

    def __call__(self, method: str, path: str, body: Optional[bytes], timeout: float) -> Tuple[int, bytes]:
        if (method, path) not in ALLOWED_REQUESTS:
            raise ProviderError("NOT_ALLOWED", f"{method} {path[:40]} is not one of the requests this deployment may send to the model server")
        if body is not None and len(body) > MAX_REQUEST_BYTES:
            raise ProviderError("REQUEST_TOO_LARGE", "the request to the model server is larger than allowed")
        connection = http.client.HTTPConnection(self.address, self.port, timeout=timeout)
        try:
            connection.connect()
            peer = connection.sock.getpeername()[0]
            if ipaddress.ip_address(peer.split("%")[0]) != ipaddress.ip_address(self.address):
                raise ProviderError("WRONG_PEER", "the connection went to a different address than the configured model server; nothing was sent")
            host = f"[{self.address}]" if ":" in self.address else self.address
            headers = {"Host": f"{host}:{self.port}"}
            if body is not None:
                headers["Content-Type"] = "application/json"
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise ProviderError("RESPONSE_TOO_LARGE", "the model server's answer is larger than allowed")
            return response.status, data  # a redirect (3xx) is NOT followed: the provider sees the status and refuses it
        finally:
            connection.close()
