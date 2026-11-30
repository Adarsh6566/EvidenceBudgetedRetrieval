"""API isolation: the research core never imports the API; the API touches no gold, sidecar, world, defect or evaluator code; it holds no
secrets, reads no credentials, binds only to loopback and talks to no network except through the local Ollama provider."""

import ast
import glob
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CODE = os.path.join(os.path.dirname(os.path.dirname(HERE)), "code")
API_FILES = sorted(glob.glob(os.path.join(CODE, "ebr_api", "*.py")))
FORBIDDEN_EBR = ("ebr.world", "ebr.gold", "ebr.defects", "ebr.render", "ebr.experiment", "ebr.inventory", "ebr.split", "ebr.questions", "ebr.corpus.snapshot")
FORBIDDEN_WORDS = ("gold", "sidecar", "chunk_map", "hidden", "required_evidence", "eu_id", "oracle", "evaluat", "defect")
NETWORK = {"socket", "ssl", "urllib", "requests", "httpx", "http", "ftplib", "smtplib", "anthropic", "openai"}


def tree(path):
    return ast.parse(open(path, encoding="utf-8").read())


def imports(path):
    out = []
    for node in ast.walk(tree(path)):
        if isinstance(node, ast.Import):
            out.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            out.append(node.module or "")
    return out


def test_the_research_core_never_imports_or_mentions_the_api():
    for path in glob.glob(os.path.join(CODE, "ebr", "**", "*.py"), recursive=True):
        assert "ebr_api" not in open(path, encoding="utf-8").read(), path


def test_the_api_files_are_the_expected_set():
    assert [os.path.basename(p) for p in API_FILES] == ["__init__.py", "__main__.py", "admin.py", "app.py", "auth.py", "erasure_log.py", "guard.py", "ids.py", "ingest.py", "migrate.py", "model_transport.py", "postgres_store.py", "roles.py", "runtime.py", "service.py", "sqlite_schema.py", "store.py"]


def test_the_api_imports_no_evaluator_world_gold_or_defect_code():
    for path in API_FILES:
        for module in imports(path):
            assert not module.startswith(FORBIDDEN_EBR), (os.path.basename(path), module)
            if module.startswith("ebr"):
                assert module.startswith(("ebr.common", "ebr.corpus.chunker", "ebr.llm", "ebr.systems", "ebr_api", "ebr_live")) or module == "ebr.corpus", (path, module)


def test_no_identifier_in_the_api_names_gold_a_sidecar_or_evaluator_data():
    for path in API_FILES:
        for node in ast.walk(tree(path)):
            names = []
            if isinstance(node, ast.Name):
                names = [node.id]
            elif isinstance(node, ast.Attribute):
                names = [node.attr]
            elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                names = [node.name]
            elif isinstance(node, ast.arg):
                names = [node.arg]
            for name in names:
                assert not any(word in name.lower() for word in FORBIDDEN_WORDS), (os.path.basename(path), name)


TRANSPORT = "model_transport.py"  # the ONE file allowed to reach the network: the allow-listed model transport (decision D3); see test_model_transport.py


def test_the_api_opens_no_network_connection_itself_and_reads_no_credentials():
    for path in API_FILES:
        source = open(path, encoding="utf-8").read()
        top = {m.split(".")[0] for m in imports(path)}
        if os.path.basename(path) == TRANSPORT:
            assert top & NETWORK == {"http"}, (path, top & NETWORK)  # exactly http.client, and nothing else
            assert "ALLOWED_REQUESTS" in source and "check_model_address" in source and "is_private" in source
        else:
            assert not top & NETWORK, (path, top & NETWORK)
        for word in ("ANTHROPIC", "OPENAI", "API_KEY", "api_key", "AUTH_TOKEN", "ACCESS_TOKEN", "Bearer", "Authorization", "getenv"):
            assert word not in source, (os.path.basename(path), word)
        remainder = source.replace("http://127.0.0.1", "").replace("http://localhost", "")  # the loopback origins of the guard's allow-list are the only URLs
        assert "http://" not in remainder and "https://" not in remainder, path


def test_the_server_binds_to_loopback_only():
    source = open(os.path.join(CODE, "ebr_api", "__main__.py"), encoding="utf-8").read()
    assert 'env.get("EBR_API_HOST", "127.0.0.1")' in source and "0.0.0.0" not in source  # loopback unless configured; the wide bind lives only in the container configuration
    assert "workers=1" in source  # the in-memory index and lock are process-local: never more than one worker


def test_the_api_dependencies_are_listed_apart_from_the_core():
    text = open(os.path.join(os.path.dirname(CODE), "requirements-api.txt"), encoding="utf-8").read()
    names = {line.split("==")[0].strip() for line in text.splitlines() if line.strip() and not line.startswith("#")}
    assert names == {"fastapi", "uvicorn", "httpx", "psycopg[binary]"}
