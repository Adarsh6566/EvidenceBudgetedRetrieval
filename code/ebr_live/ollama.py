"""Local Ollama provider: implements ``ebr.llm.types.Provider`` against the Ollama server on THIS machine.

* LOCAL ONLY: the host and port are module constants (``localhost:11434``); no constructor argument, environment variable or response
  can change them. The real transport uses ``http.client`` (no proxy support, no redirects), connects to the loopback addresses directly
  (``localhost`` resolves to ::1 first on Windows and costs ~2 s per request) and refuses any peer that is not a loopback address.
* DISABLED BY DEFAULT: constructing a provider needs ``enabled=True``; ``from_environment`` additionally needs ``EBR_OLLAMA_ENABLE=1``.
  Construction never touches the network and no model name is assumed (``EBR_OLLAMA_MODEL`` or an explicit argument).
* STRUCTURED OUTPUT: ``format`` is part of the ``ModelConfig`` (so of every cache key): ``"json"`` (Ollama JSON mode, default),
  ``"schema"`` (a JSON Schema per role that mirrors what ``ebr.llm.grounding`` accepts) or ``"none"``. Grounding still verifies everything.
* Errors raise ``ProviderError`` with a short code (TIMEOUT, UNREACHABLE, NOT_LOOPBACK, HTTP_<status>, SERVER_ERROR, BAD_ENVELOPE, NOT_DONE),
  which the client records as ``provider_error``. Responses are never partially trusted.
* Latency is measured with an injected monotonic clock and returned on the response; local inference has price 0 (``local_prices``).

Nothing here is deterministic: reproducibility comes from the response cache, not from the model.
"""

from __future__ import annotations

import http.client
import json
import os
import time
from typing import Callable, Mapping, Optional, Tuple

from ebr.llm.ledger import ModelPrice, PriceTable
from ebr.llm.types import LLMError, LLMRequest, LLMResponse, ModelConfig, ProviderError

__all__ = ["HOST", "PORT", "BASE_URL", "ENABLE_VARIABLE", "MODEL_VARIABLE", "OllamaProvider", "make_config", "local_prices", "http_transport",
           "ROLE_SCHEMAS", "PROVIDER_NAME"]

HOST = "localhost"
PORT = 11434
BASE_URL = f"http://{HOST}:{PORT}"
ENABLE_VARIABLE = "EBR_OLLAMA_ENABLE"
MODEL_VARIABLE = "EBR_OLLAMA_MODEL"
PROVIDER_NAME = "ollama"
LOOPBACK = ("127.0.0.1", "::1")
FORMATS = ("json", "schema", "none")
ALLOWED_PARAMS = ("format", "num_ctx", "seed", "think")
THINK_MODES = ("default", "off")  # "off" sends Ollama's top-level ``think: false`` (reasoning models then answer without a thinking phase)
DEFAULT_TIMEOUT_SECONDS = 120

_NULLABLE_STRING = {"type": ["string", "null"]}
ROLE_SCHEMAS = {
    "analyse": {"type": "object", "properties": {"subject": _NULLABLE_STRING, "attribute": _NULLABLE_STRING},
                "required": ["subject", "attribute"], "additionalProperties": False},
    "read": {"type": "object", "properties": {"statements": {"type": "array", "items": {
        "type": "object", "properties": {k: {"type": "string"} for k in ("subject", "attribute", "value", "quote")},
        "required": ["subject", "attribute", "value", "quote"], "additionalProperties": False}}},
             "required": ["statements"], "additionalProperties": False},
}

Transport = Callable[[str, str, Optional[bytes], float], Tuple[int, bytes]]  # (method, path, body, timeout) -> (status, body)


def make_config(model_id: str, *, seed: int = 0, num_ctx: Optional[int] = None, response_format: str = "json", think: str = "default") -> ModelConfig:
    """The ``ModelConfig`` of a local model. Everything that changes behaviour is a parameter, hence part of the cache key.

    ``think="off"`` sends Ollama's ``think: false``; ``"default"`` leaves the model's own behaviour. The value is always recorded in the
    config, so a thinking and a non-thinking run can never share a cache entry."""
    if response_format not in FORMATS:
        raise LLMError("CONFIG", f"response_format must be one of {list(FORMATS)}, got {response_format!r}")
    if think not in THINK_MODES:
        raise LLMError("CONFIG", f"think must be one of {list(THINK_MODES)}, got {think!r}")
    params = [("format", response_format), ("seed", seed), ("think", think)]
    if num_ctx is not None:
        params.append(("num_ctx", num_ctx))
    return ModelConfig(PROVIDER_NAME, model_id, tuple(sorted(params)))


def local_prices(config: ModelConfig) -> PriceTable:
    """Local inference costs nothing: price 0 for this model, so the ledger works unchanged and reports cost 0."""
    return PriceTable({config.model_id: ModelPrice(0, 0)})


def http_transport(method: str, path: str, body: Optional[bytes], timeout: float) -> Tuple[int, bytes]:
    """The only code that opens a socket. Talks to ``localhost:11434`` over loopback only; no proxy, no redirect.

    The name ``localhost`` resolves to ``::1`` first on Windows, and Ollama listens on IPv4 only, so connecting by name costs about two
    seconds per request while the IPv6 attempt fails. The loopback addresses are therefore tried directly, IPv4 first, with the Host header
    still ``localhost:11434``. A peer outside loopback is refused before anything is sent."""
    last: Optional[OSError] = None
    for address in LOOPBACK:
        connection = http.client.HTTPConnection(address, PORT, timeout=timeout)
        try:
            try:
                connection.connect()
            except ConnectionRefusedError as exc:  # nothing listens on this loopback address: try the other one
                last = exc
                continue
            peer = connection.sock.getpeername()[0]
            if peer not in LOOPBACK:
                raise ProviderError("NOT_LOOPBACK", f"the connection went to a non-loopback address; refusing to send anything")
            headers = {"Host": f"{HOST}:{PORT}"}
            if body is not None:
                headers["Content-Type"] = "application/json"
            connection.request(method, path, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, response.read()
        finally:
            connection.close()
    raise last if last is not None else ConnectionRefusedError("no loopback address accepted the connection")


class OllamaProvider:
    def __init__(self, config: ModelConfig, *, enabled: bool = False, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
                 transport: Transport = http_transport, clock: Callable[[], int] = time.monotonic_ns) -> None:
        if enabled is not True:
            raise LLMError("DISABLED", "the Ollama provider is disabled by default; pass enabled=True (or use from_environment with "
                                       f"{ENABLE_VARIABLE}=1) to use it")
        if config.provider != PROVIDER_NAME:
            raise LLMError("CONFIG", f"expected a config for provider {PROVIDER_NAME!r}, got {config.provider!r}")
        params = dict(config.params)
        unknown = sorted(set(params) - set(ALLOWED_PARAMS))
        if unknown:
            raise LLMError("CONFIG", f"unsupported model parameters {unknown}; supported: {list(ALLOWED_PARAMS)}")
        if params.get("format", "json") not in FORMATS:
            raise LLMError("CONFIG", f"format must be one of {list(FORMATS)}")
        if params.get("think", "default") not in THINK_MODES:
            raise LLMError("CONFIG", f"think must be one of {list(THINK_MODES)}")
        for name in ("seed", "num_ctx"):
            if name in params and (isinstance(params[name], bool) or not isinstance(params[name], int) or params[name] < 0):
                raise LLMError("CONFIG", f"{name} must be a non-negative integer")
        if not isinstance(timeout_seconds, (int, float)) or isinstance(timeout_seconds, bool) or timeout_seconds <= 0:
            raise LLMError("CONFIG", "timeout_seconds must be a positive number")
        self.config, self._params, self._timeout = config, params, float(timeout_seconds)
        self._transport, self._clock = transport, clock
        self.calls = 0

    @classmethod
    def from_environment(cls, env: Mapping[str, str] = os.environ, *, model_id: Optional[str] = None, num_ctx: Optional[int] = None,
                         think: str = "default", **kwargs) -> "OllamaProvider":
        """Enabled only by ``EBR_OLLAMA_ENABLE=1``. The model comes from the argument or ``EBR_OLLAMA_MODEL``; there is no default model."""
        if env.get(ENABLE_VARIABLE) != "1":
            raise LLMError("DISABLED", f"set {ENABLE_VARIABLE}=1 to enable the local Ollama provider")
        model = model_id or env.get(MODEL_VARIABLE, "")
        if not model.strip():
            raise LLMError("CONFIG", f"name the model with {MODEL_VARIABLE} or model_id (no default model is assumed)")
        return cls(make_config(model.strip(), num_ctx=num_ctx, think=think), enabled=True, **kwargs)

    # ------------------------------------------------------------------ requests

    def _body(self, request: LLMRequest) -> bytes:
        messages = ([{"role": "system", "content": request.system}] if request.system else []) + [{"role": "user", "content": request.user}]
        options = {"temperature": request.temperature_milli / 1000, "num_predict": request.max_tokens}
        for name in ("seed", "num_ctx"):
            if name in self._params:
                options[name] = self._params[name]
        body = {"model": self.config.model_id, "messages": messages, "stream": False, "options": options}
        if self._params.get("think", "default") == "off":
            body["think"] = False
        mode = self._params.get("format", "json")
        if mode == "json":
            body["format"] = "json"
        elif mode == "schema":
            if request.role not in ROLE_SCHEMAS:
                raise LLMError("CONFIG", f"no JSON schema for role {request.role!r}")
            body["format"] = ROLE_SCHEMAS[request.role]
        return json.dumps(body, sort_keys=True).encode("utf-8")

    def _send(self, method: str, path: str, body: Optional[bytes]) -> Tuple[int, bytes]:
        try:
            return self._transport(method, path, body, self._timeout)
        except ProviderError:
            raise
        except (TimeoutError, http.client.HTTPException) as exc:
            code = "TIMEOUT" if isinstance(exc, TimeoutError) else "UNREACHABLE"
            raise ProviderError(code, f"{type(exc).__name__} talking to the local server") from exc
        except OSError as exc:  # connection refused, reset, DNS failure
            raise ProviderError("UNREACHABLE", f"cannot reach the local Ollama server at {BASE_URL}: {type(exc).__name__}") from exc

    def complete(self, request: LLMRequest) -> LLMResponse:
        body = self._body(request)
        started = self._clock()
        status, raw = self._send("POST", "/api/chat", body)
        latency_ms = max(0, (self._clock() - started) // 1_000_000)
        self.calls += 1
        data = _json_object(raw, status)
        if status != 200:
            raise ProviderError(f"HTTP_{status}", _error_text(data) or f"the server answered HTTP {status}")
        if "error" in data:
            raise ProviderError("SERVER_ERROR", _error_text(data))
        message = data.get("message")
        if not isinstance(message, dict) or not isinstance(message.get("content"), str):
            raise ProviderError("BAD_ENVELOPE", "the reply has no message content")
        if data.get("done") is not True:
            raise ProviderError("NOT_DONE", "the reply is not marked done")
        reason = data.get("done_reason")
        return LLMResponse(message["content"], _count(data.get("prompt_eval_count")), _count(data.get("eval_count")), 0,
                           reason if isinstance(reason, str) and reason else "stop", self.config.model_id, "provider", latency_ms)

    def list_models(self) -> list:
        """Names of the models installed locally (``GET /api/tags``). Used only by the explicit ``check`` command; never by a run."""
        status, raw = self._send("GET", "/api/tags", None)
        data = _json_object(raw, status)
        if status != 200:
            raise ProviderError(f"HTTP_{status}", _error_text(data) or f"the server answered HTTP {status}")
        models = data.get("models")
        if not isinstance(models, list):
            raise ProviderError("BAD_ENVELOPE", "the reply has no model list")
        return sorted(m["name"] for m in models if isinstance(m, dict) and isinstance(m.get("name"), str))


def _json_object(raw: bytes, status: int) -> dict:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        if status != 200:
            return {}
        raise ProviderError("BAD_ENVELOPE", "the reply is not JSON") from None
    if not isinstance(value, dict):
        if status != 200:
            return {}
        raise ProviderError("BAD_ENVELOPE", "the reply is not a JSON object")
    return value


def _error_text(data: dict) -> str:
    value = data.get("error")
    return value[:200] if isinstance(value, str) else ""


def _count(value) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0
