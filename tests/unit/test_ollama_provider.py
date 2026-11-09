"""Local Ollama provider (``code/ebr_live/ollama.py``): behaviour, local-only enforcement and compatibility with the ``ebr.llm`` components.

No test opens a socket or needs Ollama: the provider takes an injected transport, and the one real transport function is exercised
against a recording stand-in for ``http.client.HTTPConnection``.
"""

import ast
import dataclasses
import glob
import http.client
import inspect
import json
import os

import pytest

import llm_support as S
from ebr.llm import cache as CA
from ebr.llm import ledger as LE
from ebr.llm import prompts as PR
from ebr.llm import providers as PV
from ebr.llm import roles as RO
from ebr.llm import systems as SY
from ebr.llm import types as T
from ebr.llm import vocabulary as VOC
from ebr.systems import policies as POL
from ebr.systems.index import Index
from ebr_live import ollama as OL
from ebr_live import ollama_cli as CLI

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "code")
QUESTION = "What is the deployment region of Alpha?"
ATTRS = VOC.default_attributes()
CHUNKS = [{"chunk_id": "c_1", "doc_id": "d_000000000000", "source": "docs", "header": "Alpha", "text": S.CHUNK}]
MODEL = "local-test-model"


def envelope(content, **over):
    data = {"model": MODEL, "message": {"role": "assistant", "content": content}, "done": True, "done_reason": "stop",
            "prompt_eval_count": 120, "eval_count": 30}
    data.update(over)
    return 200, json.dumps(data).encode()


class Transport:
    """Records every request; ``reply`` is a (status, bytes) pair, an exception to raise, or a function of the decoded request body."""

    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def __call__(self, method, path, body, timeout):
        self.calls.append((method, path, json.loads(body) if body else None, timeout))
        reply = self.reply(self.calls[-1][2]) if callable(self.reply) else self.reply
        if isinstance(reply, BaseException):
            raise reply
        return reply


class Clock:
    def __init__(self, *ticks):
        self.ticks = list(ticks)

    def __call__(self):
        return self.ticks.pop(0)


def provider(reply, config=None, **kwargs):
    transport = Transport(reply)
    return OL.OllamaProvider(config or OL.make_config(MODEL), enabled=True, transport=transport, **kwargs), transport


def stack(reply, **kwargs):
    p, transport = provider(reply, **kwargs)
    cache = CA.ResponseCache()
    ledger = LE.Ledger(OL.local_prices(p.config))
    return PV.CachedClient(p, cache, ledger), p, transport, cache, ledger


# --------------------------------------------------------------------------- disabled by default


def test_the_provider_cannot_be_constructed_without_explicit_enabling_and_never_touches_the_network_on_construction():
    config = OL.make_config(MODEL)
    for kwargs in ({}, {"enabled": False}, {"enabled": 1}, {"enabled": "yes"}):
        with pytest.raises(T.LLMError) as info:
            OL.OllamaProvider(config, **kwargs)
        assert info.value.code == "DISABLED"
    boom = Transport(AssertionError("no call may happen during construction"))
    OL.OllamaProvider(config, enabled=True, transport=boom)
    assert boom.calls == []


def test_from_environment_needs_the_enable_variable_set_to_exactly_one_and_a_named_model():
    for env in ({}, {OL.ENABLE_VARIABLE: "0"}, {OL.ENABLE_VARIABLE: "true"}, {OL.ENABLE_VARIABLE: ""}, {OL.MODEL_VARIABLE: MODEL}):
        with pytest.raises(T.LLMError) as info:
            OL.OllamaProvider.from_environment(env)
        assert info.value.code == "DISABLED"
    with pytest.raises(T.LLMError) as info:
        OL.OllamaProvider.from_environment({OL.ENABLE_VARIABLE: "1"})
    assert info.value.code == "CONFIG"  # no default model
    p = OL.OllamaProvider.from_environment({OL.ENABLE_VARIABLE: "1", OL.MODEL_VARIABLE: f" {MODEL} "}, transport=Transport(envelope("{}")))
    assert p.config == OL.make_config(MODEL) and p.config.provider == "ollama"
    assert OL.OllamaProvider.from_environment({OL.ENABLE_VARIABLE: "1"}, model_id="other").config.model_id == "other"


def test_the_provider_reads_only_its_own_variables_and_no_other_credentials():
    source = open(os.path.join(CODE, "ebr_live", "ollama.py"), encoding="utf-8").read()
    for forbidden in ("ANTHROPIC", "OPENAI", "API_KEY", "TOKEN", "OLLAMA_HOST", "HTTP_PROXY", "getenv"):
        assert forbidden not in source.replace("EBR_OLLAMA", ""), forbidden
    env_reads = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Attribute) and n.attr == "environ"]
    assert len(env_reads) == 1  # only the default of from_environment's mapping argument


# --------------------------------------------------------------------------- configuration


def test_the_config_carries_every_behaviour_changing_setting_so_each_variant_has_its_own_cache_key():
    assert OL.make_config(MODEL).params == (("format", "json"), ("seed", 0), ("think", "default"))
    assert OL.make_config(MODEL, num_ctx=4096, response_format="schema", seed=7, think="off").params == (
        ("format", "schema"), ("num_ctx", 4096), ("seed", 7), ("think", "off"))
    request = S.request(role="analyse")
    keys = {CA.cache_key(OL.make_config(MODEL, **kw), request) for kw in ({}, {"seed": 1}, {"response_format": "none"}, {"num_ctx": 2048}, {"think": "off"})}
    assert len(keys) == 5
    for bad in ({"response_format": "xml"}, {"think": "on"}, {"think": True}):
        with pytest.raises(T.LLMError):
            OL.make_config(MODEL, **bad)
    for params in ((("temperature", 1),), (("format", "json"), ("top_p", 1)), (("format", "yaml"),), (("seed", -1),), (("seed", "x"),)):
        with pytest.raises(T.LLMError):
            OL.OllamaProvider(T.ModelConfig("ollama", MODEL, tuple(sorted(params))), enabled=True, transport=Transport(envelope("{}")))
    with pytest.raises(T.LLMError):
        OL.OllamaProvider(T.ModelConfig("fake", MODEL), enabled=True, transport=Transport(envelope("{}")))
    for timeout in (0, -1, True, "5"):
        with pytest.raises(T.LLMError):
            OL.OllamaProvider(OL.make_config(MODEL), enabled=True, timeout_seconds=timeout, transport=Transport(envelope("{}")))


def test_local_inference_has_price_zero_and_other_models_stay_unpriced():
    config = OL.make_config(MODEL)
    assert LE.call_cost_micro_usd(10_000, 10_000, OL.local_prices(config).price(MODEL)) == 0
    with pytest.raises(T.LLMError):
        OL.local_prices(config).price("another-model")


# --------------------------------------------------------------------------- the request


def test_a_json_mode_request_uses_the_chat_endpoint_with_the_exact_prompt_texts_and_options():
    p, transport = provider(envelope("{}"), timeout_seconds=9)
    request = PR.ANALYSE_V1.render({"question": QUESTION, "attributes": PR.format_attributes(ATTRS)})
    p.complete(request)
    ((method, path, body, timeout),) = transport.calls
    assert (method, path, timeout) == ("POST", "/api/chat", 9.0)
    assert body == {"model": MODEL, "stream": False, "format": "json",
                    "messages": [{"role": "system", "content": request.system}, {"role": "user", "content": request.user}],
                    "options": {"temperature": 0.0, "num_predict": request.max_tokens, "seed": 0}}
    assert request.prompt_sha256 == PR.ANALYSE_V1.sha256  # the prompt is the pinned one, not adapted for this provider


def test_think_off_sends_the_top_level_think_false_and_default_sends_nothing_and_the_context_limit_reaches_the_options():
    off, off_transport = provider(envelope("{}"), config=OL.make_config(MODEL, num_ctx=4096, think="off"))
    off.complete(S.request(role="read"))
    body = off_transport.calls[0][2]
    assert body["think"] is False and body["options"]["num_ctx"] == 4096 and "think" not in body["options"]
    plain, plain_transport = provider(envelope("{}"))
    plain.complete(S.request(role="read"))
    assert "think" not in plain_transport.calls[0][2] and "num_ctx" not in plain_transport.calls[0][2]["options"]
    enabled = OL.OllamaProvider.from_environment({OL.ENABLE_VARIABLE: "1"}, model_id=MODEL, num_ctx=4096, think="off", transport=Transport(envelope("{}")))
    assert dict(enabled.config.params) == {"format": "json", "num_ctx": 4096, "seed": 0, "think": "off"}


def test_the_cli_defaults_to_a_4096_token_context_and_thinking_off():
    captured = {}

    class Stop(Exception):
        pass

    def fake(**kwargs):
        captured.update(kwargs)
        raise T.LLMError("STOP", "stop here")
    import unittest.mock as mock
    with mock.patch.object(OL.OllamaProvider, "from_environment", side_effect=lambda **kw: fake(**kw)):
        assert CLI.main(["check", "--model", MODEL]) == 2
    assert (captured["num_ctx"], captured["think"], captured["model_id"]) == (4096, "off", MODEL)


def test_schema_mode_sends_the_role_schema_and_none_mode_sends_no_format():
    schema_provider, transport = provider(envelope("{}"), config=OL.make_config(MODEL, response_format="schema", num_ctx=2048))
    schema_provider.complete(S.request(role="analyse"))
    schema_provider.complete(S.request(role="read"))
    assert transport.calls[0][2]["format"] == OL.ROLE_SCHEMAS["analyse"] and transport.calls[1][2]["format"] == OL.ROLE_SCHEMAS["read"]
    assert transport.calls[0][2]["options"]["num_ctx"] == 2048
    with pytest.raises(T.LLMError):
        schema_provider.complete(S.request(role="unknown"))
    plain, plain_transport = provider(envelope("{}"), config=OL.make_config(MODEL, response_format="none"))
    plain.complete(S.request(role="read", temperature_milli=250))
    assert "format" not in plain_transport.calls[0][2] and plain_transport.calls[0][2]["options"]["temperature"] == 0.25
    assert len(transport.calls) == 2  # the unknown-role request never reached the transport


def test_the_role_schemas_describe_exactly_what_the_grounding_layer_parses():
    assert sorted(OL.ROLE_SCHEMAS["analyse"]["properties"]) == ["attribute", "subject"] and OL.ROLE_SCHEMAS["analyse"]["additionalProperties"] is False
    item = OL.ROLE_SCHEMAS["read"]["properties"]["statements"]["items"]
    assert sorted(item["properties"]) == ["attribute", "quote", "subject", "value"] and item["required"] == sorted(item["properties"], key=item["required"].index)


# --------------------------------------------------------------------------- the response, latency and errors


def test_a_reply_becomes_a_response_with_usage_finish_reason_and_measured_latency():
    p, _ = provider(envelope("{\"a\": 1}", done_reason="length", prompt_eval_count=77, eval_count=5), clock=Clock(2_000_000_000, 2_250_900_000))
    response = p.complete(S.request(role="read"))
    assert (response.text, response.input_tokens, response.output_tokens, response.cache_read_tokens) == ("{\"a\": 1}", 77, 5, 0)
    assert (response.finish_reason, response.model_id, response.source, response.latency_ms) == ("length", MODEL, "provider", 250)
    assert p.calls == 1


def test_missing_counts_default_to_zero_and_a_missing_done_reason_is_stop():
    p, _ = provider((200, json.dumps({"message": {"content": "{}"}, "done": True}).encode()))
    response = p.complete(S.request())
    assert (response.input_tokens, response.output_tokens, response.finish_reason) == (0, 0, "stop")
    p, _ = provider(envelope("{}", prompt_eval_count="many", eval_count=-4, done_reason=""))
    response = p.complete(S.request())
    assert (response.input_tokens, response.output_tokens, response.finish_reason) == (0, 0, "stop")


@pytest.mark.parametrize("reply, code", [
    (TimeoutError("slow"), "TIMEOUT"),
    (ConnectionRefusedError("down"), "UNREACHABLE"),
    (ConnectionResetError("reset"), "UNREACHABLE"),
    (http.client.RemoteDisconnected("gone"), "UNREACHABLE"),
    ((404, json.dumps({"error": "model 'x' not found"}).encode()), "HTTP_404"),
    ((500, b"<html>oops</html>"), "HTTP_500"),
    ((200, b"not json"), "BAD_ENVELOPE"),
    ((200, b"[1]"), "BAD_ENVELOPE"),
    ((200, json.dumps({"error": "out of memory"}).encode()), "SERVER_ERROR"),
    ((200, json.dumps({"done": True}).encode()), "BAD_ENVELOPE"),
    ((200, json.dumps({"message": {"content": 5}, "done": True}).encode()), "BAD_ENVELOPE"),
    (envelope("{}", done=False), "NOT_DONE"),
    (T.ProviderError("NOT_LOOPBACK", "x"), "NOT_LOOPBACK"),
])
def test_every_transport_or_envelope_failure_is_a_provider_error_with_a_short_code(reply, code):
    p, _ = provider(reply)
    with pytest.raises(T.ProviderError) as info:
        p.complete(S.request())
    assert info.value.code == code and isinstance(info.value, T.LLMError)


def test_error_text_from_the_server_is_truncated():
    p, _ = provider((500, json.dumps({"error": "x" * 5000}).encode()))
    with pytest.raises(T.ProviderError) as info:
        p.complete(S.request())
    assert len(info.value.message) <= 200


def test_list_models_reads_the_tags_endpoint_and_nothing_else():
    p, transport = provider((200, json.dumps({"models": [{"name": "b:latest"}, {"name": "a"}, {"nope": 1}]}).encode()))
    assert p.list_models() == ["a", "b:latest"]
    assert transport.calls == [("GET", "/api/tags", None, 120.0)]
    with pytest.raises(T.ProviderError):
        provider((200, json.dumps({"models": "x"}).encode()))[0].list_models()
    with pytest.raises(T.ProviderError) as info:
        provider(ConnectionRefusedError())[0].list_models()
    assert info.value.code == "UNREACHABLE"


# --------------------------------------------------------------------------- local-only enforcement


class FakeConnection:
    instances = []

    def __init__(self, host, port, timeout=None, peer="127.0.0.1"):
        self.args, self.sent, self.closed, self.peer = (host, port, timeout), [], False, peer
        self.sock = self
        FakeConnection.instances.append(self)

    def connect(self):
        pass

    def getpeername(self):
        return (self.peer, 11434)

    def request(self, method, path, body=None, headers=None):
        self.sent.append((method, path, body, headers))

    def getresponse(self):
        outer = self

        class R:
            status = 200

            def read(self):
                return b"{}"
        return R()

    def close(self):
        self.closed = True


def test_the_real_transport_connects_only_to_localhost_11434_and_refuses_a_non_loopback_peer(monkeypatch):
    assert (OL.HOST, OL.PORT, OL.BASE_URL) == ("localhost", 11434, "http://localhost:11434")
    monkeypatch.setenv("HTTP_PROXY", "http://evil.example:3128")
    monkeypatch.setenv("OLLAMA_HOST", "http://evil.example:11434")
    FakeConnection.instances = []
    monkeypatch.setattr(http.client, "HTTPConnection", FakeConnection)
    assert OL.http_transport("POST", "/api/chat", b"{}", 5.0) == (200, b"{}")
    (connection,) = FakeConnection.instances
    assert connection.args == ("127.0.0.1", 11434, 5.0) and connection.closed  # loopback directly: "localhost" tries ::1 first and costs ~2 s
    assert connection.sent == [("POST", "/api/chat", b"{}", {"Host": "localhost:11434", "Content-Type": "application/json"})]
    for peer in ("10.0.0.7", "93.184.216.34", "::ffff:10.0.0.7"):
        FakeConnection.instances = []
        monkeypatch.setattr(http.client, "HTTPConnection", lambda host, port, timeout=None, peer=peer: FakeConnection(host, port, timeout, peer))
        with pytest.raises(T.ProviderError) as info:
            OL.http_transport("POST", "/api/chat", b"{}", 5.0)
        assert info.value.code == "NOT_LOOPBACK" and FakeConnection.instances[0].sent == [] and FakeConnection.instances[0].closed
    FakeConnection.instances = []
    class Ipv4Refused(FakeConnection):
        def connect(self):
            if self.args[0] == "127.0.0.1":
                raise ConnectionRefusedError("nothing on IPv4")
    monkeypatch.setattr(http.client, "HTTPConnection", lambda host, port, timeout=None: Ipv4Refused(host, port, timeout, "::1"))
    assert OL.http_transport("GET", "/api/tags", None, 1.0)[0] == 200  # IPv6 loopback is local too, tried when IPv4 refuses
    assert [i.args[0] for i in FakeConnection.instances] == ["127.0.0.1", "::1"] and FakeConnection.instances[1].sent == [("GET", "/api/tags", None, {"Host": "localhost:11434"})]
    FakeConnection.instances = []

    class AllRefused(FakeConnection):
        def connect(self):
            raise ConnectionRefusedError("down")
    monkeypatch.setattr(http.client, "HTTPConnection", lambda host, port, timeout=None: AllRefused(host, port, timeout))
    with pytest.raises(ConnectionRefusedError):
        OL.http_transport("GET", "/api/tags", None, 1.0)  # the provider maps this to UNREACHABLE
    assert all(i.closed for i in FakeConnection.instances)


def test_no_constructor_argument_or_function_parameter_can_name_another_host():
    for obj in (OL.OllamaProvider.__init__, OL.OllamaProvider.from_environment, OL.http_transport, OL.make_config):
        names = set(inspect.signature(obj).parameters)
        assert not names & {"host", "port", "url", "base_url", "endpoint", "address", "proxy"}, (obj, names)


def test_the_source_names_one_host_and_no_other_url_or_network_module():
    source = open(os.path.join(CODE, "ebr_live", "ollama.py"), encoding="utf-8").read()
    assert source.count("http://") == 1 and 'BASE_URL = f"http://{HOST}:{PORT}"' in source  # the only URL, built from the two constants
    assert "https://" not in source
    tree = ast.parse(source)
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {(n.module or "").split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not imported & {"urllib", "requests", "httpx", "socket", "ssl", "ftplib", "smtplib", "anthropic", "openai"}
    assert imported <= {"__future__", "http", "json", "os", "time", "typing", "ebr"}


def test_the_deterministic_package_never_imports_or_mentions_the_live_package():
    for path in glob.glob(os.path.join(CODE, "ebr", "**", "*.py"), recursive=True):
        assert "ebr_live" not in open(path, encoding="utf-8").read(), path


# --------------------------------------------------------------------------- compatibility with the ebr.llm components


def test_latency_is_a_validated_response_field_recorded_for_provider_calls_only_and_kept_out_of_the_cache_file():
    assert T.LLMResponse("x", 1, 1, 0, "stop", "m").latency_ms == 0
    for bad in (-1, 1.5, True, "3"):
        with pytest.raises(T.LLMError):
            T.LLMResponse("x", 1, 1, 0, "stop", "m", "provider", bad)
    client, p, transport, cache, ledger = stack(envelope(S.dumps({"subject": "Alpha", "attribute": "region"})), clock=Clock(0, 40_000_000, 50_000_000, 50_000_000))
    analyser = RO.LLMAnalyzer(client, ATTRS)
    assert analyser.analyse(QUESTION) == POL.Analysis("Alpha", "region", f"Alpha {VOC.ATTRIBUTE_PHRASES['region']}")
    assert analyser.analyse(QUESTION).subject == "Alpha"  # second call: cache
    first, second = ledger.entries()
    assert (first.source, first.latency_ms, first.input_tokens, first.output_tokens, first.cost_inference_micro_usd, first.cost_billed_micro_usd) == ("provider", 40, 120, 30, 0, 0)
    assert (second.source, second.cache_hit, second.latency_ms) == ("cache", True, 0)
    assert LE.Ledger.totals(ledger.entries())["latency_ms"] == 40 and len(transport.calls) == 1
    assert b"latency" not in cache.to_jsonl_bytes()
    replay = PV.ReplayProvider(p.config, CA.ResponseCache.from_jsonl_bytes(cache.to_jsonl_bytes()))
    assert replay.complete(PR.ANALYSE_V1.render({"question": QUESTION, "attributes": RO.LLMAnalyzer(client, ATTRS)._listing})).latency_ms == 0


def test_the_reader_extracts_grounded_statements_from_a_local_model_reply():
    client, _, transport, _, ledger = stack(envelope(S.GOOD_STATEMENTS))
    found = RO.LLMReader(client, S.ATTRS).candidates("c_1", 2, S.CHUNK)
    assert [(c.attribute, c.value) for c in found] == [("region", "us-east"), ("tier", "tier-1")]
    assert ledger.entries()[0].outcome == "ok" and ledger.entries()[0].model_id == MODEL
    request_text = json.dumps(transport.calls[0][2])
    assert "c_1" not in request_text  # the chunk id never reaches the model


@pytest.mark.parametrize("reply, outcome", [
    (envelope(""), "empty_response"),
    (envelope("   \n"), "empty_response"),
    (envelope("Alpha is in us-east"), "parse_error"),
    (envelope("{\"subject\": \"Alpha\", \"attri", done_reason="length"), "parse_error"),
    (envelope(S.dumps({"subject": "Zed", "attribute": "region"})), "grounding_error"),
    (TimeoutError("slow"), "provider_error"),
    ((500, b"boom"), "provider_error"),
])
def test_local_failures_degrade_gracefully_land_in_their_own_ledger_class_and_are_never_evidence_based(reply, outcome):
    client, _, _, cache, ledger = stack(reply)
    policy = SY.build_policies(Index(CHUNKS), RO.LLMReader(client, S.ATTRS), RO.LLMAnalyzer(client, S.ATTRS))["hybrid-k3-suff"]
    out = policy.run(QUESTION)
    assert outcome in {e.outcome for e in ledger.entries()} and LE.failure_counts(ledger.entries())[outcome] >= 1
    assert out.response_type == "abstain" and not LE.abstention_is_evidence_based(out.response_type, ledger.entries())
    if outcome == "provider_error":
        assert len(cache) == 0  # an outage is never stored as an answer
    strict_client, _, _, _, _ = stack(reply)
    expected = {"provider_error": T.ProviderError, "empty_response": T.EmptyResponse, "parse_error": T.ParseError, "grounding_error": T.GroundingError}[outcome]
    with pytest.raises(expected):
        RO.LLMAnalyzer(strict_client, S.ATTRS, strict=True).analyse(QUESTION)


def test_an_ollama_reply_cut_off_at_the_token_limit_is_ledgered_as_a_failure_and_not_cached_while_a_normal_one_is():
    cut = envelope(S.dumps({"subject": "Alpha", "attribute": "region"}), done_reason="length")
    client, _, transport, cache, ledger = stack(cut)
    RO.LLMAnalyzer(client, S.ATTRS).analyse(QUESTION)
    RO.LLMAnalyzer(client, S.ATTRS).analyse(QUESTION)
    assert len(transport.calls) == 2 and len(cache) == 0
    assert [(e.finish_reason, e.outcome, e.detail) for e in ledger.entries()] == [("length", "parse_error", "INCOMPLETE")] * 2
    client, _, transport, cache, ledger = stack(envelope(S.dumps({"subject": "Alpha", "attribute": "region"})))
    RO.LLMAnalyzer(client, S.ATTRS).analyse(QUESTION)
    RO.LLMAnalyzer(client, S.ATTRS).analyse(QUESTION)
    assert len(transport.calls) == 1 and len(cache) == 1 and [e.outcome for e in ledger.entries()] == ["ok", "ok"]


def answering(body):
    """A fake Ollama that behaves like a competent local model: it answers analyse and read requests from the request text."""
    user = body["messages"][-1]["content"]
    if user.startswith("Question:"):
        return envelope(S.dumps({"subject": "Alpha", "attribute": "region"}))
    return envelope(S.GOOD_STATEMENTS)


def test_all_five_policies_share_one_provider_client_cache_reader_and_analyser_and_one_model_call_per_distinct_input():
    client, p, transport, cache, ledger = stack(answering)
    reader, analyser = RO.LLMReader(client, S.ATTRS), RO.LLMAnalyzer(client, S.ATTRS)
    policies = SY.build_policies(Index(CHUNKS), reader, analyser)
    assert set(policies) == {"bm25-k3", "hybrid-k3", "hybrid-k3-suff", "hybrid-k7-suff", "budgeted"}
    assert all(pol.reader is reader and pol.analyzer is analyser for pol in policies.values())
    assert analyser.client is reader.client is client and client.provider is p and client.cache is cache and client.ledger is ledger
    outputs, per_policy = {}, {}
    for name, pol in policies.items():
        before_calls, before_entries = len(transport.calls), len(ledger)
        outputs[name] = pol.run(QUESTION)
        per_policy[name] = (len(transport.calls) - before_calls, ledger.entries()[before_entries:])
    assert {n: (o.response_type, o.final_values) for n, o in outputs.items()} == {n: ("answer", ("us-east",)) for n in policies}
    first = next(iter(policies))
    assert per_policy[first][0] == 2 and [e.source for e in per_policy[first][1]] == ["provider", "provider"]  # the first policy pays for the model calls
    for name in list(policies)[1:]:  # every later policy is served entirely by the shared cache through the same client
        calls, entries = per_policy[name]
        assert calls == 0 and entries and all(e.source == "cache" and e.cache_hit and e.cost_billed_micro_usd == 0 and e.latency_ms == 0 for e in entries), name
    assert len(transport.calls) == 2 == p.calls  # one analyse and one read, however many policies asked
    assert {c[2]["model"] for c in transport.calls} == {MODEL} and {json.dumps(c[2]["options"], sort_keys=True) for c in transport.calls} == {
        json.dumps({"num_predict": 200, "seed": 0, "temperature": 0.0}, sort_keys=True), json.dumps({"num_predict": 1200, "seed": 0, "temperature": 0.0}, sort_keys=True)}
    assert sum(e.cache_hit for e in ledger.entries()) == len(ledger) - 2 and LE.run_is_clean(ledger.entries())
    assert {e.prompt_sha256 for e in ledger.entries()} == {PR.ANALYSE_V1.sha256, PR.READ_V1.sha256}


def test_a_saved_cache_replays_a_local_run_with_zero_provider_calls():
    client, p, transport, cache, ledger = stack(answering)
    SY.build_policies(Index(CHUNKS), RO.LLMReader(client, S.ATTRS), RO.LLMAnalyzer(client, S.ATTRS))["budgeted"].run(QUESTION)
    saved = cache.to_jsonl_bytes()
    replay_ledger = LE.Ledger(OL.local_prices(p.config))
    replay = PV.CachedClient(PV.ReplayProvider(p.config, CA.ResponseCache.from_jsonl_bytes(saved)), CA.ResponseCache(), replay_ledger)
    again = SY.build_policies(Index(CHUNKS), RO.LLMReader(replay, S.ATTRS), RO.LLMAnalyzer(replay, S.ATTRS))["budgeted"].run(QUESTION)
    assert again.final_values == ("us-east",) and {e.source for e in replay_ledger.entries()} == {"replay"} and len(transport.calls) == 2


def test_the_cli_refuses_to_run_unless_enabled_and_reports_the_reason_without_touching_the_network(monkeypatch, capsys):
    monkeypatch.delenv(OL.ENABLE_VARIABLE, raising=False)
    monkeypatch.setattr(OL, "http_transport", lambda *a, **k: (_ for _ in ()).throw(AssertionError("network used")))
    for command in (["check"], ["analyse", QUESTION], ["read", "x.txt"]):
        assert CLI.main(command + ["--model", MODEL]) == 2
    assert "DISABLED" in capsys.readouterr().err
    monkeypatch.setenv(OL.ENABLE_VARIABLE, "1")
    monkeypatch.delenv(OL.MODEL_VARIABLE, raising=False)
    assert CLI.main(["check"]) == 2 and "CONFIG" in capsys.readouterr().err
