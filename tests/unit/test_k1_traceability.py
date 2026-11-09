"""K1 traceability: each K1 test maps to a Validation Plan row (docs/M1-VALIDATION-PLAN.md section 1).

Tasks K1 requires T-U3 to T-U7 and T-U22. This file checks that (a) every one of those IDs exists in the
Validation Plan, (b) every K1 test file carries a ``vp`` marker for exactly those IDs, and (c) no test
in the K1 files lacks a marker or claims an ID outside K1.
"""

import ast
import glob
import os
import re

K1_IDS = {"T-U3", "T-U4", "T-U5", "T-U6", "T-U7", "T-U22"}

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
VALIDATION_PLAN = os.path.join(REPO, "docs", "M1-VALIDATION-PLAN.md")


def _markers_by_test():
    result = {}
    for path in sorted(glob.glob(os.path.join(HERE, "test_k1_*.py"))):
        if os.path.basename(path) == os.path.basename(__file__):
            continue
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                ids = set()
                for deco in node.decorator_list:
                    if (
                        isinstance(deco, ast.Call)
                        and isinstance(deco.func, ast.Attribute)
                        and deco.func.attr == "vp"
                    ):
                        ids.add(deco.args[0].value)
                result[(os.path.basename(path), node.name)] = ids
    return result


def test_traceability_every_k1_id_is_a_validation_plan_row():
    with open(VALIDATION_PLAN, encoding="utf-8") as handle:
        plan = handle.read()
    for test_id in sorted(K1_IDS):
        assert re.search(rf"^\| {re.escape(test_id)} \|", plan, flags=re.M), test_id


def test_traceability_every_k1_test_has_exactly_one_known_vp_marker_and_all_ids_are_covered():
    markers = _markers_by_test()
    assert markers, "no K1 tests found"
    covered = set()
    for (filename, name), ids in markers.items():
        assert len(ids) == 1, f"{filename}::{name} must carry exactly one vp marker, has {sorted(ids)}"
        assert ids <= K1_IDS, f"{filename}::{name} claims {sorted(ids)}"
        covered |= ids
        # the test name states the ID it implements
        assert next(iter(ids)).replace("-", "_") in name, f"{name} does not name {sorted(ids)}"
    assert covered == K1_IDS, sorted(K1_IDS - covered)
