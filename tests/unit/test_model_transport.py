"""The allow-listed model transport (decision D3): one literal private address, two requests, no redirects, no proxy, bounded sizes, a checked peer. Real sockets on loopback;
no model, no network beyond 127.0.0.1.
"""

import http.client
import http.server
import json
import os
import threading
import time

import pytest

from ebr.llm.types import ProviderError
from ebr_api import app as APP
from ebr_api import model_transport as MT
from ebr_live import ollama


class Stub:
    """A tiny HTTP server that records what it is asked and answers with what the test says."""

    def __init__(self, handler=None):
        self.requests = []
        stub = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _answer(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                stub.requests.append({"method": self.command, "path": self.path, "host": self.headers.get("Host"), "type": self.headers.get("Content-Type"), "body": body})
                status, headers, payload = (handler or (lambda req: (200, {}, b"{}")))(stub.requests[-1])
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = do_POST = do_PUT = do_DELETE = _answer

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stub():
    made = []

    def make(handler=None):
        s = Stub(handler)
        made.append(s)
        return s

    yield make
    for s in made:
        s.close()


# --------------------------------------------------------------------------- the address


@pytest.mark.parametrize("value", ["127.0.0.1", "::1", "10.0.0.5", "172.30.250.10", "172.16.0.1", "192.168.1.1", "169.254.1.1", "fc00::1", " 127.0.0.1 "])
def test_loopback_link_local_and_private_literals_are_accepted(value):
    assert MT.check_model_address(value) == MT.check_model_address(value.strip())


@pytest.mark.parametrize("value", ["", "localhost", "example.org", "host.docker.internal", "model-gate", "0.0.0.0", "::", "224.0.0.1", "ff02::1", "8.8.8.8", "1.1.1.1", "172.15.0.1",
                                   "172.32.0.1", "2001:4860:4860::8888", "240.0.0.1", "127.0.0.1:11434", "http://127.0.0.1", "10.0.0.5/8", "1.2.3", None])
def test_names_the_unspecified_address_multicast_and_every_public_address_are_refused(value):
    with pytest.raises(MT.ModelAddressError):
        MT.check_model_address(value)


def test_the_port_must_be_a_port_number_and_nothing_resolves_a_name(monkeypatch):
    import socket
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(AssertionError("a name was resolved")))
    for port in (0, 70000, True, "11434", None):
        with pytest.raises(MT.ModelAddressError):
            MT.AllowListedTransport("127.0.0.1", port)
    for bad in ("localhost", "example.org"):
        with pytest.raises(MT.ModelAddressError):
            MT.AllowListedTransport(bad)  # rejected as text, before any lookup could happen
    assert MT.MODEL_PORT == 11434 and MT.ALLOWED_REQUESTS == {("POST", "/api/chat"), ("GET", "/api/tags")}


# --------------------------------------------------------------------------- the requests


def test_only_the_two_known_requests_are_sent_and_anything_else_never_opens_a_connection(stub):
    server = stub()
    transport = MT.AllowListedTransport("127.0.0.1", server.port)
    for method, path in (("GET", "/"), ("GET", "/api/chat"), ("POST", "/api/tags"), ("POST", "/api/generate"), ("DELETE", "/api/delete"), ("POST", "/api/pull"), ("GET", "/api/tags?x=1"),
                         ("GET", "//evil.example/api/tags"), ("GET", "http://evil.example/api/tags"), ("get", "/api/tags"), ("POST", "/api/chat/../pull")):
        with pytest.raises(ProviderError) as caught:
            transport(method, path, b"{}" if method == "POST" else None, 2.0)
        assert caught.value.code == "NOT_ALLOWED"
    assert server.requests == []  # not one of them reached the server


def test_the_two_allowed_requests_work_with_the_right_headers_and_body(stub):
    server = stub(lambda r: (200, {}, b'{"models": []}'))
    transport = MT.AllowListedTransport("127.0.0.1", server.port)
    assert transport("GET", "/api/tags", None, 2.0) == (200, b'{"models": []}')
    assert transport("POST", "/api/chat", b'{"a": 1}', 2.0)[0] == 200
    assert [(r["method"], r["path"]) for r in server.requests] == [("GET", "/api/tags"), ("POST", "/api/chat")]
    assert server.requests[0]["host"] == f"127.0.0.1:{server.port}" and server.requests[1]["body"] == b'{"a": 1}' and server.requests[1]["type"] == "application/json"
    assert server.requests[0]["type"] is None


def test_a_redirect_is_returned_to_the_caller_and_never_followed(stub):
    elsewhere = stub()
    server = stub(lambda r: (302, {"Location": f"http://127.0.0.1:{elsewhere.port}/api/tags"}, b""))
    status, body = MT.AllowListedTransport("127.0.0.1", server.port)("GET", "/api/tags", None, 2.0)
    assert status == 302 and elsewhere.requests == []
    provider = ollama.OllamaProvider(ollama.make_config("m"), enabled=True, transport=MT.AllowListedTransport("127.0.0.1", server.port))
    with pytest.raises(ProviderError) as caught:
        provider.list_models()
    assert caught.value.code == "HTTP_302"  # the provider treats it as the error it is


def test_the_proxy_environment_is_ignored(stub, monkeypatch):
    server = stub()
    for name in ("HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        monkeypatch.setenv(name, "http://127.0.0.1:1")  # nothing listens there: a transport that honoured it would fail
    monkeypatch.setenv("NO_PROXY", "")
    assert MT.AllowListedTransport("127.0.0.1", server.port)("GET", "/api/tags", None, 2.0)[0] == 200
    assert [r["path"] for r in server.requests] == ["/api/tags"]


def test_request_and_response_sizes_are_capped(stub, monkeypatch):
    monkeypatch.setattr(MT, "MAX_RESPONSE_BYTES", 100)
    monkeypatch.setattr(MT, "MAX_REQUEST_BYTES", 50)
    server = stub(lambda r: (200, {}, b"x" * 500))
    transport = MT.AllowListedTransport("127.0.0.1", server.port)
    with pytest.raises(ProviderError) as big_answer:
        transport("GET", "/api/tags", None, 2.0)
    assert big_answer.value.code == "RESPONSE_TOO_LARGE"
    before = len(server.requests)
    with pytest.raises(ProviderError) as big_request:
        transport("POST", "/api/chat", b"y" * 51, 2.0)
    assert big_request.value.code == "REQUEST_TOO_LARGE" and len(server.requests) == before  # refused before connecting


def test_a_connection_that_lands_on_another_address_sends_nothing(monkeypatch):
    sent = []

    class Sock:
        def getpeername(self):
            return ("10.9.9.9", 11434)

    class Connection:
        def __init__(self, host, port, timeout=None):
            self.sock = Sock()

        def connect(self):
            pass

        def request(self, *a, **k):
            sent.append(a)

        def close(self):
            pass

    monkeypatch.setattr(http.client, "HTTPConnection", Connection)
    with pytest.raises(ProviderError) as caught:
        MT.AllowListedTransport("10.0.0.5")("GET", "/api/tags", None, 1.0)
    assert caught.value.code == "WRONG_PEER" and sent == []


def test_a_slow_server_times_out_and_an_unreachable_one_is_a_provider_error_not_a_crash(stub):
    server = stub(lambda r: (time.sleep(1.0) or (200, {}, b"{}")))
    with pytest.raises(TimeoutError):
        MT.AllowListedTransport("127.0.0.1", server.port)("GET", "/api/tags", None, 0.2)
    provider = ollama.OllamaProvider(ollama.make_config("m"), enabled=True, transport=MT.AllowListedTransport("127.0.0.1", 1))  # nothing listens on port 1
    with pytest.raises(ProviderError) as caught:
        provider.list_models()
    assert caught.value.code == "UNREACHABLE"


def test_the_provider_works_end_to_end_through_the_transport(stub):
    reply = {"message": {"role": "assistant", "content": '{"subject": null, "attribute": null}'}, "done": True, "done_reason": "stop", "prompt_eval_count": 5, "eval_count": 3}

    def handler(request):
        if request["path"] == "/api/tags":
            return 200, {}, json.dumps({"models": [{"name": "some-model:latest"}]}).encode()
        return 200, {}, json.dumps(reply).encode()

    server = stub(handler)
    provider = ollama.OllamaProvider(ollama.make_config("some-model"), enabled=True, transport=MT.AllowListedTransport("127.0.0.1", server.port))
    assert provider.list_models() == ["some-model:latest"]
    from ebr.llm import prompts
    request = prompts.ANALYSE_V1.render({"question": "What is X?", "attributes": "region"})
    response = provider.complete(request)
    assert response.text == '{"subject": null, "attribute": null}' and response.finish_reason == "stop"
    chat = [r for r in server.requests if r["path"] == "/api/chat"][0]
    assert json.loads(chat["body"])["model"] == "some-model" and chat["host"].startswith("127.0.0.1:")


# --------------------------------------------------------------------------- configuration


def test_the_server_uses_the_allow_listed_transport_only_when_a_model_address_is_configured():
    plain = APP.build_provider({"EBR_OLLAMA_ENABLE": "1", "EBR_OLLAMA_MODEL": "m"})
    assert plain._transport is ollama.http_transport  # development: the research provider's own loopback transport
    hosted = APP.build_provider({"EBR_OLLAMA_ENABLE": "1", "EBR_OLLAMA_MODEL": "m", "EBR_MODEL_ADDRESS": "172.30.250.10"})
    assert isinstance(hosted._transport, MT.AllowListedTransport) and hosted._transport.address == "172.30.250.10" and hosted._transport.port == 11434
    assert APP.build_provider({"EBR_MODEL_ADDRESS": "172.30.250.10"}) is None  # an address alone does not switch the model on
    for bad in ("localhost", "model-gate", "8.8.8.8", "0.0.0.0", "http://10.0.0.5"):
        with pytest.raises(APP.StartupConfigError):
            APP.build_provider({"EBR_OLLAMA_ENABLE": "1", "EBR_OLLAMA_MODEL": "m", "EBR_MODEL_ADDRESS": bad})


def test_the_transport_is_the_only_api_module_that_can_reach_the_network():
    import ast
    code = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "code", "ebr_api")
    importers = []
    for name in sorted(os.listdir(code)):
        if name.endswith(".py"):
            tree = ast.parse(open(os.path.join(code, name), encoding="utf-8").read())
            modules = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
            if modules & {"socket", "http", "urllib", "ssl", "ftplib", "smtplib", "requests", "httpx", "aiohttp"}:
                importers.append(name)
    assert importers == ["model_transport.py"]
