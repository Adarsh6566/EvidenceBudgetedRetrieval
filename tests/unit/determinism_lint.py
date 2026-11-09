"""AST scan for forbidden sources of non-determinism (M1-GENERATOR-DESIGN section 4.3; Validation T-U7).

This is a test-support module, not part of ``code/ebr``. It is rule-based and conservative, and it
reports a finding per violation; it never executes the scanned code.

Rules
  DET-IMPORT      import of ``random``, ``numpy.random``, ``uuid``, ``time`` or ``locale``
  DET-NOW         ``datetime.now`` / ``utcnow`` / ``today`` (any ``.now()``-style clock read)
  DET-LISTDIR     ``os.listdir`` not passed directly to ``sorted(...)``
  DET-HASH        the builtin ``hash(...)`` (salted per process)
  DET-FLOAT       a float literal, a ``float(...)`` call or true division ``/`` (float arithmetic),
                  except in ``questions/bm25_min.py`` (the documented F3 exception)
  DET-SET-ITER    iterating directly over a set display, set comprehension, ``set(...)`` or
                  ``frozenset(...)``
"""

from __future__ import annotations

import ast
import os
from dataclasses import dataclass

RULES = ("DET-IMPORT", "DET-NOW", "DET-LISTDIR", "DET-HASH", "DET-FLOAT", "DET-SET-ITER")

FORBIDDEN_MODULES = ("random", "numpy.random", "uuid", "time", "locale")
FLOAT_EXEMPT_SUFFIX = "questions/bm25_min.py"
CLOCK_NAMES = ("now", "utcnow", "today")


@dataclass(frozen=True)
class Finding:
    path: str
    line: int
    rule: str
    detail: str


def _dotted(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _forbidden_module(name: str) -> bool:
    return any(name == m or name.startswith(m + ".") for m in FORBIDDEN_MODULES)


def scan_source(source: str, path: str) -> list[Finding]:
    """Findings for one module. ``path`` is a posix-style relative path used for the float exemption."""
    tree = ast.parse(source, filename=path)
    float_exempt = path.replace("\\", "/").endswith(FLOAT_EXEMPT_SUFFIX)
    findings: list[Finding] = []

    def add(node: ast.AST, rule: str, detail: str) -> None:
        findings.append(Finding(path, getattr(node, "lineno", 0), rule, detail))

    sorted_args = {
        id(arg)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "sorted"
        for arg in node.args[:1]
    }

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _forbidden_module(alias.name):
                    add(node, "DET-IMPORT", f"import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if _forbidden_module(module):
                add(node, "DET-IMPORT", f"from {module} import ...")
            elif module == "numpy" and any(a.name == "random" for a in node.names):
                add(node, "DET-IMPORT", "from numpy import random")
        elif isinstance(node, ast.Call):
            func = node.func
            dotted = _dotted(func)
            if isinstance(func, ast.Name) and func.id == "hash":
                add(node, "DET-HASH", "hash(...)")
            if isinstance(func, ast.Name) and func.id == "float" and not float_exempt:
                add(node, "DET-FLOAT", "float(...)")
            if isinstance(func, ast.Attribute) and func.attr in CLOCK_NAMES:
                owner = _dotted(func.value).split(".")[-1]
                if owner in ("datetime", "date"):
                    add(node, "DET-NOW", dotted + "()")
            if dotted in ("os.listdir", "listdir") and id(node) not in sorted_args:
                add(node, "DET-LISTDIR", "os.listdir without sorted(...)")
            if dotted.startswith("numpy.random") or dotted.startswith("np.random"):
                add(node, "DET-IMPORT", dotted)
        elif isinstance(node, ast.Constant) and isinstance(node.value, float) and not float_exempt:
            add(node, "DET-FLOAT", f"float literal {node.value!r}")
        elif isinstance(node, (ast.BinOp, ast.AugAssign)) and isinstance(node.op, ast.Div) and not float_exempt:
            add(node, "DET-FLOAT", "true division '/'")
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            iterable = node.iter
            is_set_call = (
                isinstance(iterable, ast.Call)
                and isinstance(iterable.func, ast.Name)
                and iterable.func.id in ("set", "frozenset")
            )
            if isinstance(iterable, (ast.Set, ast.SetComp)) or is_set_call:
                add(node if hasattr(node, "lineno") else iterable, "DET-SET-ITER", "iteration over a set")
    return sorted(findings, key=lambda f: (f.path, f.line, f.rule, f.detail))


def scan_tree(root: str) -> tuple[list[str], list[Finding]]:
    """Scan every ``.py`` file under ``root`` (sorted traversal). Returns (files scanned, findings)."""
    files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d != "__pycache__")
        for name in sorted(filenames):
            if name.endswith(".py"):
                files.append(os.path.join(dirpath, name))
    findings: list[Finding] = []
    for file_path in files:
        rel = os.path.relpath(file_path, root).replace("\\", "/")
        with open(file_path, encoding="utf-8") as handle:
            findings.extend(scan_source(handle.read(), rel))
    return [os.path.relpath(f, root).replace("\\", "/") for f in files], findings
