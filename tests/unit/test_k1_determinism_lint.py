"""K1 tests for the determinism lint (Validation Plan T-U7).

  T-U7  Determinism lint - AST scan of ``code/ebr/`` for forbidden calls (Gen section 4.3):
        ``random.``, ``numpy.random``, ``uuid``, ``time.time``, ``datetime.now``, unsorted ``os.listdir``,
        ``hash(``, float literals outside ``questions/bm25_min.py``.
        Expected: zero findings; a seeded bad fixture module is flagged.
"""

import os

import pytest

import determinism_lint as lint

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
CODE_EBR = os.path.join(REPO, "code", "ebr")
BAD_FIXTURE = os.path.join(REPO, "tests", "fixtures", "determinism_bad_fixture.py.txt")


def _rules(findings):
    return sorted({f.rule for f in findings})


@pytest.mark.vp("T-U7")
def test_T_U7_code_ebr_has_zero_findings_and_the_scan_really_covers_k1():
    files, findings = lint.scan_tree(CODE_EBR)
    for expected in ("__init__.py", "common/__init__.py", "common/canonical.py", "common/rng.py", "common/ids.py"):
        assert expected in files
    assert findings == [], findings


@pytest.mark.vp("T-U7")
def test_T_U7_deliberately_invalid_fixture_is_flagged_for_every_rule():
    with open(BAD_FIXTURE, encoding="utf-8") as handle:
        source = handle.read()
    findings = lint.scan_source(source, "tests/fixtures/determinism_bad_fixture.py")
    assert _rules(findings) == sorted(lint.RULES)
    by_rule = {}
    for f in findings:
        by_rule[f.rule] = by_rule.get(f.rule, 0) + 1
    assert by_rule["DET-IMPORT"] >= 5  # random, uuid, time, numpy.random, from random
    assert by_rule["DET-NOW"] == 1
    assert by_rule["DET-HASH"] == 1
    assert by_rule["DET-LISTDIR"] == 1  # the sorted(os.listdir(...)) line is allowed
    assert by_rule["DET-FLOAT"] == 3  # literal, float(...), '/'
    assert by_rule["DET-SET-ITER"] == 1


@pytest.mark.vp("T-U7")
@pytest.mark.parametrize(
    "snippet, rule",
    [
        ("import random", "DET-IMPORT"),
        ("from numpy import random", "DET-IMPORT"),
        ("import numpy.random as r", "DET-IMPORT"),
        ("import uuid", "DET-IMPORT"),
        ("import time", "DET-IMPORT"),
        ("import locale", "DET-IMPORT"),
        ("import datetime\nx = datetime.datetime.now()", "DET-NOW"),
        ("from datetime import datetime\nx = datetime.utcnow()", "DET-NOW"),
        ("from datetime import date\nx = date.today()", "DET-NOW"),
        ("import os\nx = os.listdir('.')", "DET-LISTDIR"),
        ("x = hash('a')", "DET-HASH"),
        ("x = 1.5", "DET-FLOAT"),
        ("x = float('1')", "DET-FLOAT"),
        ("x = 1 / 2", "DET-FLOAT"),
        ("x = 4\nx /= 2", "DET-FLOAT"),
        ("for i in set([1]):\n    pass", "DET-SET-ITER"),
        ("y = [i for i in {1, 2}]", "DET-SET-ITER"),
        ("y = [i for i in frozenset([1])]", "DET-SET-ITER"),
    ],
)
def test_T_U7_each_forbidden_construct_is_detected(snippet, rule):
    assert rule in _rules(lint.scan_source(snippet, "ebr/example.py"))


@pytest.mark.vp("T-U7")
@pytest.mark.parametrize(
    "snippet",
    [
        "import os\nx = sorted(os.listdir('.'))",
        "x = 3 // 2\ny = 2 ** 64\nz = 1 << 8",
        "x = isinstance(3, float)",
        "import hashlib\nx = hashlib.sha256(b'').hexdigest()",
        "for i in sorted({3, 1, 2}):\n    pass",
        "import datetime\nx = datetime.date(2026, 9, 30)",
    ],
)
def test_T_U7_permitted_constructs_are_not_flagged(snippet):
    assert lint.scan_source(snippet, "ebr/example.py") == []


@pytest.mark.vp("T-U7")
def test_T_U7_float_exception_applies_only_to_bm25_min_and_only_to_floats():
    source = "k1 = 1.2\nb = 0.75\nscore = k1 / b\nimport random\n"
    in_bm25 = lint.scan_source(source, "questions/bm25_min.py")
    elsewhere = lint.scan_source(source, "questions/generate.py")
    assert _rules(in_bm25) == ["DET-IMPORT"]  # floats allowed, the random import still flagged
    assert "DET-FLOAT" in _rules(elsewhere)
