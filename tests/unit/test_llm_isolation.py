"""Offline LLM foundation, part 6: research isolation of the LLM layer, and its traceability.

  T-L1       the layer imports nothing that could carry gold data, sidecars, world generation or evaluator structures, and none of the
             policies imports the LLM layer; the layer has no network, clock, environment, file or process capability at all.
  LLM-OFFLINE  identifier scan, the interface the policies depend on, and the traceability of these tests.

"No live API in this stage" is enforced here: any import of a network, time, OS or process module, or any call to open/eval/exec,
fails the suite.
"""

import ast
import glob
import inspect
import os

import pytest

from ebr.llm import roles as RO
from ebr.llm import systems as SY
from ebr.systems import policies as POL

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
LLM_FILES = sorted(glob.glob(os.path.join(REPO, "code", "ebr", "llm", "*.py")))
SYSTEMS_FILES = sorted(glob.glob(os.path.join(REPO, "code", "ebr", "systems", "*.py")))
ALLOWED_STDLIB = {"__future__", "re", "dataclasses", "typing"}
ALLOWED_EBR = ("ebr.common", "ebr.llm", "ebr.systems")
FORBIDDEN_EBR = ("ebr.world", "ebr.gold", "ebr.defects", "ebr.corpus", "ebr.render", "ebr.experiment", "ebr.inventory", "ebr.split",
                 "ebr.questions.generate", "ebr.questions.render")
CAPABILITIES = {"os", "sys", "socket", "ssl", "urllib", "http", "subprocess", "time", "datetime", "random", "uuid", "requests", "httpx", "ftplib",
                "smtplib", "shutil", "pathlib", "io", "importlib", "ctypes", "threading", "asyncio", "multiprocessing", "tempfile", "glob", "pickle",
                "anthropic", "openai"}
FORBIDDEN_WORDS = ("gold", "sidecar", "chunk_map", "hidden", "required_evidence", "eu_id", "snapshot", "assignment", "oracle", "base_qid", "fact_id",
                   "statement_ref", "asserted", "world", "reserved", "anchor", "evaluat", "defect", "variant", "secret", "api_key", "token_value")
BANNED_NAME_CALLS = {"open", "eval", "exec", "compile", "__import__", "input"}  # builtins
BANNED_ATTRIBUTE_CALLS = {"getenv", "system", "popen", "urlopen", "connect", "request", "read_text", "write_text", "write_bytes", "read_bytes"}  # re.compile is fine


def imports(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.extend(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            out.append(node.module or "")
    return out


def identifiers(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            out.append(node.id)
        elif isinstance(node, ast.Attribute):
            out.append(node.attr)
        elif isinstance(node, ast.arg):
            out.append(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out.append(node.name)
        elif isinstance(node, ast.keyword) and node.arg:
            out.append(node.arg)
        elif isinstance(node, ast.alias):
            out.append(node.asname or node.name)
    return out


@pytest.mark.vp("T-L1")
def test_T_L1_the_llm_layer_imports_only_the_standard_library_subset_ebr_common_ebr_llm_and_the_policy_types():
    names = [os.path.basename(p) for p in LLM_FILES]
    assert names == ["__init__.py", "cache.py", "grounding.py", "ledger.py", "limitations.py", "prompts.py", "providers.py", "roles.py", "systems.py", "types.py", "vocabulary.py"]
    for path in LLM_FILES:
        for module in imports(path):
            top = module.split(".")[0]
            if top != "ebr":
                assert top in ALLOWED_STDLIB, (os.path.basename(path), module)
            else:
                assert module.startswith(ALLOWED_EBR) and not module.startswith(FORBIDDEN_EBR), (os.path.basename(path), module)
    systems_users = {os.path.basename(p) for p in LLM_FILES if any(m.startswith("ebr.systems") for m in imports(p))}
    assert systems_users == {"roles.py", "systems.py", "providers.py"} - {"providers.py"} or systems_users == {"roles.py", "systems.py"}


@pytest.mark.vp("T-L1")
def test_T_L1_the_llm_layer_has_no_network_clock_environment_file_or_process_capability():
    for path in LLM_FILES:
        name = os.path.basename(path)
        assert not {m.split(".")[0] for m in imports(path)} & CAPABILITIES, name
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                banned = BANNED_NAME_CALLS if isinstance(node.func, ast.Name) else BANNED_ATTRIBUTE_CALLS
                callee = node.func.id if isinstance(node.func, ast.Name) else node.func.attr if isinstance(node.func, ast.Attribute) else ""
                assert callee not in banned, (name, callee)
        source = open(path, encoding="utf-8").read()
        assert "environ" not in source and "http://" not in source and "https://" not in source, name


@pytest.mark.vp("T-L1")
def test_T_L1_no_policy_or_retrieval_module_imports_the_llm_layer():
    for path in SYSTEMS_FILES + [os.path.join(REPO, "code", "ebr", "questions", "bm25_min.py")]:
        assert not [m for m in imports(path) if m.startswith("ebr.llm")], os.path.basename(path)
    assert "ebr.llm" not in inspect.getsource(POL)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_no_identifier_in_the_llm_layer_names_gold_a_sidecar_the_world_or_evaluator_data():
    for path in LLM_FILES:
        for name in identifiers(path):
            lowered = name.lower()
            assert not any(word in lowered for word in FORBIDDEN_WORDS), (os.path.basename(path), name)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_collaborators_expose_exactly_the_methods_the_policies_call_with_the_same_signatures():
    assert list(inspect.signature(RO.LLMAnalyzer.analyse).parameters) == list(inspect.signature(POL.QueryAnalyzer.analyse).parameters) == ["self", "query"]
    assert list(inspect.signature(RO.LLMReader.candidates).parameters) == list(inspect.signature(POL.Reader.candidates).parameters) == ["self", "chunk_id", "rank", "text"]
    assert list(inspect.signature(SY.build_policies).parameters) == ["index", "reader", "analyzer"]
    for cls in (POL.BM25Policy, POL.HybridPolicy, POL.SufficiencySingleShot, POL.BudgetedPolicy):
        assert list(inspect.signature(cls.run).parameters) == ["self", "query"]  # the policy interface is untouched
        assert list(inspect.signature(cls.__init__).parameters)[:4] == ["self", "index", "reader", "analyzer"]
    assert list(POL.SystemOutput.__dataclass_fields__) == ["policy", "query", "analysis", "response_type", "final_values", "answer_text", "claims",
                                                           "answer_confidence_permille", "calls", "decisions", "n_ret", "tokens_read", "cost_proxy", "unique_tokens_read"]


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_llm_roles_take_text_only_and_return_the_baseline_types():
    sig = inspect.signature(RO.LLMReader.candidates)
    assert sig.parameters["text"].annotation in (str, "str") and sig.parameters["chunk_id"].annotation in (str, "str")
    assert sig.return_annotation in (list, "list")
    assert inspect.signature(RO.LLMAnalyzer.analyse).parameters["query"].annotation in (str, "str")
    assert inspect.signature(RO.LLMAnalyzer.analyse).return_annotation in (POL.Analysis, "Analysis")


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_llm_tests_traceability_every_test_maps_to_exactly_one_known_requirement():
    plan_text = open(os.path.join(REPO, "docs", "M1-VALIDATION-PLAN.md"), encoding="utf-8").read()
    in_plan, own_scope = {"T-L1", "T-I1"}, {"LLM-OFFLINE"}  # the Validation Plan has no row for the LLM layer, so it has its own scope id
    for requirement in sorted(in_plan):
        assert f"| {requirement} |" in plan_text, requirement
    covered, count = set(), 0
    for path in sorted(glob.glob(os.path.join(HERE, "test_llm_*.py"))):
        tree = ast.parse(open(path, encoding="utf-8").read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and "llm_tests_traceability" not in node.name:
                ids_ = {d.args[0].value for d in node.decorator_list
                        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "vp"}
                assert len(ids_) == 1 and ids_ <= in_plan | own_scope, (os.path.basename(path), node.name, ids_)
                assert node.name.startswith("test_" + next(iter(ids_)).replace("-", "_") + "_"), node.name
                covered |= ids_
                count += 1
    assert covered == in_plan | own_scope and count > 60, (sorted((in_plan | own_scope) - covered), count)
