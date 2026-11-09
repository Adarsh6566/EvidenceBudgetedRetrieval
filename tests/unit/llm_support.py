"""Shared helpers for the offline LLM-layer tests (not a test module). Nothing here touches a network or a clock."""

from ebr.common import canonical
from ebr.llm import cache as CA
from ebr.llm import ledger as LE
from ebr.llm import prompts as PR
from ebr.llm import providers as PV
from ebr.llm import types as T

CONFIG = T.ModelConfig("fake", "fake-m1", (("seed", 0),))
PRICES = LE.PriceTable({"fake-m1": LE.ModelPrice(3_000_000, 15_000_000)})
ATTRS = (PR.AttributeSpec("region", "deployment region; region", "deployment region"), PR.AttributeSpec("tier", "service tier; tier", "service tier"))
FRAMES = {"service.region": ["{subject} is deployed to {value}."], "service.tier": ["The service tier of {subject} is {value}."]}
CHUNK = "# Alpha\n\n- Alpha is deployed to us-east.\n\n- The service tier of Alpha is tier-1."


def dumps(obj):
    return canonical.canonical_dumps(obj)


def statements(*items):
    return dumps({"statements": [{"subject": s, "attribute": a, "value": v, "quote": q} for s, a, v, q in items]})


GOOD_STATEMENTS = statements(("Alpha", "region", "us-east", "Alpha is deployed to us-east."),
                             ("Alpha", "tier", "tier-1", "The service tier of Alpha is tier-1."))


def make_client(handlers, cache=None, config=CONFIG, prices=PRICES):
    provider = PV.FakeProvider(config, handlers)
    ledger = LE.Ledger(prices)
    return PV.CachedClient(provider, cache if cache is not None else CA.ResponseCache(), ledger), provider, ledger


def request(user="hello", role="read", prompt_sha=None, **over):
    kwargs = dict(role=role, prompt_name="p.v1", prompt_sha256=prompt_sha or "a" * 64, system="sys", user=user, max_tokens=100, temperature_milli=0)
    kwargs.update(over)
    return T.LLMRequest(**kwargs)
