"""Shared helpers for the API tests (not a test module): a fake model that understands two attributes, and an app factory.

Nothing here needs Ollama or a network. The fake answers the analyse and read prompts by simple pattern matching on the REQUEST FIELDS,
exactly as a real model sees them (the question; the chunk text).
"""

import re

from fastapi.testclient import TestClient

from ebr.common import canonical
from ebr.llm import providers as PV
from ebr.llm import types as T
from ebr_api import ids as IDS
from ebr_api.app import create_app
from ebr_api.auth import WorkspaceContext

LOCAL = WorkspaceContext(IDS.LEGACY_WORKSPACE_ID, None)  # what single-user local mode (EBR_AUTH_MODE=off) acts as
CONFIG = T.ModelConfig("fake", "fake-api-model", (("seed", 0),))
ENTITIES = ("Orion Gateway", "Quartz Ledger")
ATTRIBUTE_WORDS = {"region": "region", "tier": "tier"}
REGION = re.compile(r"The deployment region of (?P<s>[A-Z][A-Za-z ]+?) is (?P<v>[\w-]+)\.")
TIER = re.compile(r"The service tier of (?P<s>[A-Z][A-Za-z ]+?) is (?P<v>tier-\d)\.")

ORION = "# Orion Gateway\n\nThe deployment region of Orion Gateway is eu-central.\n\nThe service tier of Orion Gateway is tier-2."
QUARTZ = "# Quartz Ledger\n\nThe deployment region of Quartz Ledger is us-west."


def analyse(request):
    question = request.field("question")
    subject = next((e for e in ENTITIES if e in question), None)
    attribute = next((a for w, a in ATTRIBUTE_WORDS.items() if w in question.lower()), None)
    return canonical.canonical_dumps({"subject": subject, "attribute": attribute})


def read(request):
    chunk = request.field("chunk")
    statements = []
    for attribute, pattern in (("region", REGION), ("tier", TIER)):
        for m in pattern.finditer(chunk):
            statements.append({"subject": m["s"], "attribute": attribute, "value": m["v"], "quote": m.group(0)})
    return canonical.canonical_dumps({"statements": statements})


def provider(handlers=None):
    return PV.FakeProvider(CONFIG, handlers or {"analyse": analyse, "read": read})


def make_client(tmp_path, fake=None, name="app.sqlite3", **kwargs):
    fake = fake if fake is not None else provider()
    kwargs.setdefault("allowed_hosts", ("testserver", "127.0.0.1", "localhost"))
    app = create_app(fake, db_path=str(tmp_path / name), use_environment=False, **kwargs)
    return TestClient(app), fake, app.state.service


def ingest(client, title, text, **extra):
    response = client.post("/documents", json={"title": title, "text": text, **extra})
    assert response.status_code == 201, response.text
    return response.json()
