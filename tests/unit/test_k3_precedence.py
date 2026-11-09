"""K3 tests: history-chain ordering and current-fact resolution (ebr.world.precedence).

Requirement traceability. Every test carries one ``vp`` marker naming the requirement it implements:

  INV-W2  M1-WORLD-MODEL-DESIGN section 7: "Every chain_id has exactly one fact with valid_to = null; supersedes
          links form a single acyclic chain ordered by valid_from; valid_to of a link = valid_from of its
          successor" (Spec section 1.2). Also Plan M1 test (2) and the unit-level basis of Validation T-I6.
  DM-3    Tasks decision DM-3 (Spec section 14): reproducible, byte-identical results; here, deterministic output
          independent of input order and of repetition.

Out of scope here (see the module docstring of ebr.world.precedence): the statement-level rank / resolve of WM section 4.
"""

import ast
import glob
import itertools
import os

import pytest

from ebr.common import rng
from ebr.world import precedence as p
from ebr.world import schema as s

REF = "2026-09-30"
SUBJECT = "svc:pricing-svc"


def link(fact_id, valid_from, valid_to=None, supersedes=None, attribute="rate_limit_rps", subject=SUBJECT):
    """A K2 Fact in a rate_limit_rps chain (history allowed) or any other catalogue attribute."""
    if attribute == "rate_limit_rps":
        value, unit, cls, src = {"t": "int", "v": 100}, "rps", "api_behaviour", "api_specs"
    else:  # service.tier: no history allowed
        value, unit, cls, src = {"t": "enum", "v": "tier-1"}, None, "org", "docs"
    return s.Fact.from_dict({
        "fact_id": fact_id, "subject": subject, "attribute": attribute, "value": value, "unit": unit,
        "valid_from": valid_from, "valid_to": valid_to, "supersedes": supersedes, "authority_class": cls,
        "chain_id": f"{subject}|{attribute}", "fact_kind": "attribute", "derived_from": [], "canonical_source": src,
    })


def good_chain():
    return [
        link("F0100", "2024-01-01", "2025-01-01"),
        link("F0101", "2025-01-01", "2026-01-01", "F0100"),
        link("F0102", "2026-01-01", None, "F0101"),
    ]


def codes(issues):
    return sorted({i.code for i in issues})


def pairs(issues):
    return sorted((i.code, i.fact_id) for i in issues)


# --------------------------------------------------------------------------- valid histories


@pytest.mark.vp("INV-W2")
def test_INV_W2_single_link_history_is_valid_and_resolves_to_itself():
    only = link("F0100", "2025-06-01")
    assert p.check_chain([only]) == ()
    assert p.order_chain([only]) == (only,)
    assert p.resolve_current([only]) is only
    assert p.check_chain([only], reference_date=REF) == ()


@pytest.mark.vp("INV-W2")
def test_INV_W2_multi_link_history_orders_oldest_to_newest_and_resolves_the_newest():
    chain = good_chain()
    ordered = p.order_chain(chain)
    assert [f.fact_id for f in ordered] == ["F0100", "F0101", "F0102"]
    assert p.resolve_current(chain).fact_id == "F0102"
    assert p.check_chain(chain, reference_date=REF) == ()


@pytest.mark.vp("INV-W2")
def test_INV_W2_older_and_newer_versions_are_related_by_supersedes_and_validity():
    ordered = p.order_chain(good_chain())
    for older, newer in zip(ordered, ordered[1:]):
        assert newer.supersedes == older.fact_id
        assert older.valid_from < newer.valid_from
        assert older.valid_to == newer.valid_from  # INV-W2
        assert older.valid_to is not None  # an older version has ended
    assert ordered[-1].valid_to is None and ordered[0].supersedes is None
    current = p.resolve_current(good_chain())
    assert all(current is not f for f in ordered[:-1])  # an older version is never returned as current


@pytest.mark.vp("INV-W2")
def test_INV_W2_result_does_not_depend_on_input_order_for_every_permutation():
    for permutation in itertools.permutations(good_chain()):
        assert [f.fact_id for f in p.order_chain(permutation)] == ["F0100", "F0101", "F0102"]
        assert p.resolve_current(permutation).fact_id == "F0102"
        assert p.check_chain(permutation, reference_date=REF) == ()


@pytest.mark.vp("INV-W2")
def test_INV_W2_resolve_world_returns_the_current_fact_of_each_chain_in_chain_id_order():
    tier = link("F0200", "2025-01-01", attribute="tier")
    other = link("F0300", "2025-02-01", subject="svc:label-svc")
    world = p.resolve_world(good_chain() + [other, tier])
    assert list(world) == ["svc:label-svc|rate_limit_rps", "svc:pricing-svc|rate_limit_rps", "svc:pricing-svc|tier"]
    assert [f.fact_id for f in world.values()] == ["F0300", "F0102", "F0200"]
    assert p.resolve_world([]) == {}


@pytest.mark.vp("INV-W2")
def test_INV_W2_the_default_reference_date_is_the_spec_date():
    assert p.SPEC_REFERENCE_DATE == "2026-09-30"  # Spec section 1.2
    at_default = [link("F0100", "2026-09-30")]
    assert p.resolve_current(at_default).fact_id == "F0100"
    with pytest.raises(p.HistoryError) as info:
        p.resolve_current([link("F0100", "2026-10-01")])
    assert info.value.code == "FUTURE_START"


# --------------------------------------------------------------------------- reference-date boundaries


@pytest.mark.vp("INV-W2")
def test_INV_W2_valid_from_on_the_reference_date_is_current_and_the_day_after_is_not():
    assert p.resolve_current([link("F0100", REF)], reference_date=REF).fact_id == "F0100"
    late = [link("F0100", "2026-10-01")]
    assert pairs(p.check_chain(late, reference_date=REF)) == [("FUTURE_START", "F0100")]
    assert p.check_chain(late) == ()  # structure only: no reference date, no reference rule
    with pytest.raises(p.HistoryError) as info:
        p.resolve_current(late, reference_date=REF)
    assert (info.value.code, info.value.fact_id, info.value.chain_id) == ("FUTURE_START", "F0100", f"{SUBJECT}|rate_limit_rps")


@pytest.mark.vp("INV-W2")
def test_INV_W2_a_predecessor_ending_on_the_reference_date_hands_over_to_its_successor():
    # Pins the K2 reading (valid_to equal to the reference date is accepted); inclusive versus exclusive end is
    # not specified (see the precedence module docstring), so this documents behaviour, not a ruling.
    chain = [link("F0100", "2025-01-01", REF), link("F0101", REF, None, "F0100")]
    assert p.check_chain(chain, reference_date=REF) == ()
    assert p.resolve_current(chain, reference_date=REF).fact_id == "F0101"


@pytest.mark.vp("INV-W2")
def test_INV_W2_a_fact_that_ends_after_the_reference_date_is_rejected():
    chain = [link("F0100", "2025-01-01", "2026-10-01"), link("F0101", "2026-10-01", None, "F0100")]
    assert pairs(p.check_chain(chain, reference_date=REF)) == [
        ("ENDED_AFTER_REFERENCE", "F0100"), ("FUTURE_START", "F0101"),
    ]
    ended_only = [link("F0100", "2025-01-01", REF)]
    assert pairs(p.check_chain(ended_only, reference_date=REF)) == [("NO_CURRENT_FACT", None)]


@pytest.mark.vp("INV-W2")
def test_INV_W2_the_reference_date_is_a_parameter_and_older_dates_move_the_boundary():
    chain = good_chain()
    assert p.resolve_current(chain, reference_date="2026-01-01").fact_id == "F0102"
    assert codes(p.check_chain(chain, reference_date="2025-12-31")) == ["ENDED_AFTER_REFERENCE", "FUTURE_START"]


@pytest.mark.vp("INV-W2")
@pytest.mark.parametrize("bad", ["2026-9-30", "20260930", "2026-02-30", "30/09/2026", "", None, 20260930])
def test_INV_W2_an_invalid_reference_date_is_rejected_before_any_chain_logic(bad):
    with pytest.raises(ValueError, match="reference_date"):
        p.resolve_current(good_chain(), reference_date=bad)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="reference_date"):
        p.resolve_world(good_chain(), reference_date=bad)  # type: ignore[arg-type]
    if bad is not None:  # check_chain accepts None: it means "structure only"
        with pytest.raises(ValueError, match="reference_date"):
            p.check_chain(good_chain(), reference_date=bad)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- broken chains


def forged(fact, **changes):
    """Bypass K2's per-record validation to model a record that was altered after construction."""
    for name, value in changes.items():
        object.__setattr__(fact, name, value)
    return fact


BROKEN = {
    "EMPTY_CHAIN": (lambda: [], [("EMPTY_CHAIN", None)]),
    "DUPLICATE_FACT_ID": (lambda: good_chain() + [good_chain()[0]], [("DUPLICATE_FACT_ID", "F0100")]),
    "MIXED_CHAIN_ID": (lambda: good_chain() + [link("F0300", "2025-01-01", subject="svc:label-svc")], [("MIXED_CHAIN_ID", "F0300")]),
    "CHAIN_ID_INCONSISTENT": (
        lambda: [forged(link("F0100", "2025-01-01"), chain_id=f"{SUBJECT}|tier")],
        [("CHAIN_ID_INCONSISTENT", "F0100")],
    ),
    "SELF_SUPERSEDES": (
        lambda: [forged(link("F0100", "2025-01-01"), supersedes="F0100")],
        [("NO_FIRST_LINK", None), ("SELF_SUPERSEDES", "F0100")],
    ),
    "DANGLING_SUPERSEDES": (
        lambda: [link("F0100", "2025-01-01", None, "F0199")],
        [("DANGLING_SUPERSEDES", "F0100"), ("NO_FIRST_LINK", None)],
    ),
    "MULTIPLE_SUCCESSORS": (
        lambda: [link("F0100", "2024-01-01", "2025-01-01"), link("F0101", "2025-01-01", None, "F0100"),
                 link("F0102", "2025-01-01", "2026-01-01", "F0100")],
        [("MULTIPLE_SUCCESSORS", "F0100")],
    ),
    "NO_FIRST_LINK+CYCLE": (
        lambda: [link("F0100", "2024-01-01", "2025-01-01", "F0101"), link("F0101", "2025-01-01", None, "F0100")],
        [("CYCLE", "F0100"), ("CYCLE", "F0101"), ("NO_FIRST_LINK", None)],
    ),
    "MULTIPLE_FIRST_LINKS": (
        lambda: [link("F0100", "2024-01-01", "2025-01-01"), link("F0101", "2025-01-01", None)],
        [("MULTIPLE_FIRST_LINKS", "F0100"), ("MULTIPLE_FIRST_LINKS", "F0101")],
    ),
    "DETACHED_LINK": (
        lambda: [link("F0100", "2024-01-01", "2025-01-01"), link("F0101", "2025-01-01", None, "F0100"),
                 link("F0102", "2025-01-01", "2026-01-01", "F0100"), link("F0103", "2026-01-01", None, "F0102")],
        [("DETACHED_LINK", "F0103"), ("MULTIPLE_CURRENT_FACTS", "F0101"), ("MULTIPLE_CURRENT_FACTS", "F0103"),
         ("MULTIPLE_SUCCESSORS", "F0100")],
    ),
    "NON_INCREASING_VALID_FROM": (
        lambda: [link("F0100", "2025-01-01", "2025-06-01"), link("F0101", "2025-01-01", None, "F0100")],
        [("NON_INCREASING_VALID_FROM", "F0101"), ("OVERLAP", "F0100")],
    ),
    "OVERLAP": (
        lambda: [link("F0100", "2024-01-01", "2025-06-01"), link("F0101", "2025-01-01", None, "F0100")],
        [("OVERLAP", "F0100")],
    ),
    "OVERLAP (predecessor never ends)": (
        lambda: [link("F0100", "2024-01-01", None), link("F0101", "2025-01-01", None, "F0100")],
        [("MULTIPLE_CURRENT_FACTS", "F0100"), ("MULTIPLE_CURRENT_FACTS", "F0101"), ("OVERLAP", "F0100")],
    ),
    "GAP": (
        lambda: [link("F0100", "2024-01-01", "2024-12-01"), link("F0101", "2025-01-01", None, "F0100")],
        [("GAP", "F0100")],
    ),
    "NO_CURRENT_FACT": (
        lambda: [link("F0100", "2024-01-01", "2025-01-01"), link("F0101", "2025-01-01", "2026-01-01", "F0100")],
        [("NO_CURRENT_FACT", None)],
    ),
    "MULTIPLE_CURRENT_FACTS": (
        lambda: [link("F0100", "2025-01-01"), link("F0101", "2025-06-01")],
        [("MULTIPLE_CURRENT_FACTS", "F0100"), ("MULTIPLE_CURRENT_FACTS", "F0101"), ("MULTIPLE_FIRST_LINKS", "F0100"),
         ("MULTIPLE_FIRST_LINKS", "F0101")],
    ),
    "LAST_LINK_NOT_CURRENT": (
        lambda: [link("F0100", "2024-01-01", None), link("F0101", "2025-01-01", "2026-01-01", "F0100")],
        [("LAST_LINK_NOT_CURRENT", "F0101"), ("OVERLAP", "F0100")],
    ),
    "HISTORY_NOT_ALLOWED": (
        lambda: [link("F0100", "2024-01-01", "2025-01-01", attribute="tier"),
                 link("F0101", "2025-01-01", None, "F0100", attribute="tier")],
        [("HISTORY_NOT_ALLOWED", "F0101")],
    ),
}


@pytest.mark.vp("INV-W2")
@pytest.mark.parametrize("name", sorted(BROKEN))
def test_INV_W2_each_broken_chain_reports_its_issue_on_the_right_fact(name):
    build, expected = BROKEN[name]
    issues = p.check_chain(build())
    assert pairs(issues) == sorted(expected, key=lambda e: (e[0], e[1] or "")), pairs(issues)
    assert all(i.code in p.ISSUE_CODES for i in issues)


@pytest.mark.vp("INV-W2")
@pytest.mark.parametrize("name", sorted(BROKEN))
def test_INV_W2_a_broken_chain_is_never_ordered_or_resolved(name):
    build, _ = BROKEN[name]
    for call in (lambda: p.order_chain(build()), lambda: p.resolve_current(build())):
        with pytest.raises(p.HistoryError):
            call()


@pytest.mark.vp("INV-W2")
def test_INV_W2_every_issue_code_is_exercised_by_a_fixture():
    produced = {code for name in BROKEN for code in codes(p.check_chain(BROKEN[name][0]()))}
    reference_rules = {"FUTURE_START", "ENDED_AFTER_REFERENCE"}  # covered by the reference-date tests
    assert produced | reference_rules == set(p.ISSUE_CODES)


# --------------------------------------------------------------------------- structured errors


@pytest.mark.vp("INV-W2")
def test_INV_W2_errors_identify_the_chain_the_fact_and_the_related_facts():
    build, _ = BROKEN["MULTIPLE_SUCCESSORS"]
    issue = p.check_chain(build())[0]
    assert (issue.code, issue.chain_id, issue.fact_id) == ("MULTIPLE_SUCCESSORS", f"{SUBJECT}|rate_limit_rps", "F0100")
    assert issue.related == ("F0101", "F0102") and "F0100" in issue.message
    with pytest.raises(p.HistoryError) as info:
        p.order_chain(build())
    err = info.value
    assert (err.code, err.chain_id, err.fact_id) == ("MULTIPLE_SUCCESSORS", f"{SUBJECT}|rate_limit_rps", "F0100")
    assert err.issues[0] == issue
    assert "MULTIPLE_SUCCESSORS" in str(err) and "F0100" in str(err) and f"{SUBJECT}|rate_limit_rps" in str(err)


@pytest.mark.vp("INV-W2")
def test_INV_W2_all_issues_are_collected_sorted_and_summarised():
    chain = [link("F0100", "2024-01-01", "2025-06-01"), link("F0101", "2025-01-01", "2026-12-31", "F0100")]
    issues = p.check_chain(chain, reference_date=REF)
    assert [(i.code, i.fact_id) for i in issues] == [
        ("OVERLAP", "F0100"), ("NO_CURRENT_FACT", None), ("ENDED_AFTER_REFERENCE", "F0101"),
    ]
    assert list(issues) == sorted(issues, key=lambda i: i.sort_key())
    with pytest.raises(p.HistoryError) as info:
        p.resolve_current(chain, reference_date=REF)
    assert len(info.value.issues) == len(issues) and "more" in str(info.value)


@pytest.mark.vp("INV-W2")
def test_INV_W2_resolve_world_reports_every_broken_chain_together():
    ok = good_chain()
    bad_a = [link("F0300", "2025-01-01", subject="svc:label-svc"), link("F0301", "2025-06-01", subject="svc:label-svc")]
    bad_b = [link("F0400", "2024-01-01", "2025-01-01", attribute="tier"), link("F0401", "2025-01-01", None, "F0400", attribute="tier")]
    with pytest.raises(p.HistoryError) as info:
        p.resolve_world(ok + bad_a + bad_b)
    chains = sorted({i.chain_id for i in info.value.issues})
    assert chains == ["svc:label-svc|rate_limit_rps", f"{SUBJECT}|tier"]  # the good chain is not reported


@pytest.mark.vp("INV-W2")
def test_INV_W2_non_fact_input_is_a_programming_error_not_a_history_issue():
    for call in (lambda: p.check_chain([{"fact_id": "F0100"}]), lambda: p.resolve_world([object()])):
        with pytest.raises(TypeError):
            call()


# --------------------------------------------------------------------------- equal dates


@pytest.mark.vp("INV-W2")
def test_INV_W2_equal_valid_from_along_a_chain_is_an_error_not_a_tie():
    chain = [link("F0100", "2025-01-01", "2025-06-01"), link("F0101", "2025-01-01", None, "F0100")]
    assert ("NON_INCREASING_VALID_FROM", "F0101") in pairs(p.check_chain(chain))
    with pytest.raises(p.HistoryError):
        p.resolve_current(chain)


@pytest.mark.vp("INV-W2")
def test_INV_W2_two_current_facts_with_identical_dates_are_never_resolved_by_choosing_one():
    a, b = link("F0100", "2025-01-01"), link("F0101", "2025-01-01")
    for chain in ([a, b], [b, a]):
        with pytest.raises(p.HistoryError) as info:
            p.resolve_current(chain)
        assert "MULTIPLE_CURRENT_FACTS" in {i.code for i in info.value.issues}


@pytest.mark.vp("INV-W2")
def test_INV_W2_records_with_valid_from_equal_to_valid_to_cannot_exist_so_no_zero_length_link_arises():
    with pytest.raises(s.SchemaError) as info:  # K2 rule, relied upon here
        link("F0100", "2025-01-01", "2025-01-01")
    assert info.value.field == "valid_to"


# --------------------------------------------------------------------------- K2 parity and non-interference


@pytest.mark.vp("INV-W2")
@pytest.mark.parametrize("name", sorted(n for n in BROKEN if n not in {
    "EMPTY_CHAIN", "CHAIN_ID_INCONSISTENT", "SELF_SUPERSEDES"}))
def test_INV_W2_k3_flags_exactly_the_broken_chains_that_k2_validate_chain_rejects(name):
    chain = BROKEN[name][0]()
    with pytest.raises(s.SchemaError):
        s.validate_chain(chain)
    assert p.check_chain(chain)


@pytest.mark.vp("INV-W2")
def test_INV_W2_k3_accepts_exactly_the_valid_chains_that_k2_validate_chain_accepts():
    valid = [[link("F0100", "2025-01-01")], good_chain(), [link("F0100", "2025-01-01", attribute="tier")]]
    for chain in valid:
        s.validate_chain(chain)
        assert p.check_chain(chain) == ()


@pytest.mark.vp("INV-W2")
@pytest.mark.parametrize(
    "chain",
    [
        [link("F0100", REF)],
        [link("F0100", "2026-10-01")],
        [link("F0100", "2025-01-01", REF), link("F0101", REF, None, "F0100")],
        [link("F0100", "2025-01-01", "2026-10-01"), link("F0101", "2026-10-01", None, "F0100")],
        [link("F0100", "2025-01-01", REF)],
    ],
)
def test_INV_W2_reference_date_rules_agree_with_k2_validate_facts(chain):
    entities = [s.Entity("svc:pricing-svc", "service", "pricing-svc", 0)]
    try:
        s.validate_facts(chain, entities, reference_date=REF)
        k2_ok = True
    except s.SchemaError:
        k2_ok = False
    assert (p.check_chain(chain, reference_date=REF) == ()) is k2_ok


@pytest.mark.vp("INV-W2")
def test_INV_W2_inputs_are_never_modified():
    chain = good_chain()
    before = [(f.fact_id, f.valid_from, f.valid_to, f.supersedes) for f in chain]
    p.check_chain(chain, reference_date=REF)
    p.order_chain(chain)
    p.resolve_current(chain)
    p.resolve_world(chain)
    assert [(f.fact_id, f.valid_from, f.valid_to, f.supersedes) for f in chain] == before


# --------------------------------------------------------------------------- determinism


@pytest.mark.vp("DM-3")
def test_DM_3_repeated_runs_give_identical_results():
    chain = good_chain()
    first = (p.order_chain(chain), p.resolve_current(chain), p.resolve_world(chain), p.check_chain(chain, reference_date=REF))
    for _ in range(25):
        assert (p.order_chain(chain), p.resolve_current(chain), p.resolve_world(chain), p.check_chain(chain, reference_date=REF)) == first


@pytest.mark.vp("DM-3")
@pytest.mark.parametrize("name", sorted(BROKEN))
def test_DM_3_issue_lists_are_identical_for_shuffled_inputs(name):
    chain = BROKEN[name][0]()
    expected = p.check_chain(chain, reference_date=REF)
    for seed in range(8):
        shuffled = list(chain)
        rng.stream(seed, "split/remainder").shuffle(shuffled)
        assert p.check_chain(shuffled, reference_date=REF) == expected


@pytest.mark.vp("DM-3")
def test_DM_3_issues_are_ordered_by_code_then_chain_then_fact_id_even_for_descending_input():
    foreign_high = link("F0301", "2025-01-01", subject="svc:label-svc")
    foreign_low = link("F0300", "2025-01-01", subject="svc:label-svc")
    chain = good_chain() + [foreign_high, foreign_low]  # raw detection order would be F0301 then F0300
    issues = p.check_chain(chain)
    assert [(i.code, i.fact_id) for i in issues] == [("MIXED_CHAIN_ID", "F0300"), ("MIXED_CHAIN_ID", "F0301")]
    assert p.check_chain(list(reversed(chain))) == issues
    with pytest.raises(p.HistoryError) as info:
        p.resolve_current(chain)
    assert [i.fact_id for i in info.value.issues] == ["F0300", "F0301"] and info.value.fact_id == "F0300"


@pytest.mark.vp("DM-3")
def test_DM_3_resolve_world_key_order_is_independent_of_input_order():
    facts = good_chain() + [link("F0300", "2025-02-01", subject="svc:label-svc"), link("F0200", "2025-01-01", attribute="tier")]
    expected = list(p.resolve_world(facts))
    for seed in range(8):
        shuffled = list(facts)
        rng.stream(seed, "split/remainder").shuffle(shuffled)
        assert list(p.resolve_world(shuffled)) == expected == sorted(expected)


# --------------------------------------------------------------------------- traceability


def test_INV_W2_k3_traceability_every_test_maps_to_exactly_one_known_requirement():
    here = os.path.dirname(os.path.abspath(__file__))
    repo = os.path.dirname(os.path.dirname(here))
    known = {"INV-W2": ("docs/M1-WORLD-MODEL-DESIGN.md", "| INV-W2 |"), "DM-3": ("docs/M1-TASKS-AND-TRACEABILITY.md", "| DM-3 |")}
    for requirement, (doc, row) in known.items():
        with open(os.path.join(repo, doc), encoding="utf-8") as handle:
            assert row in handle.read(), (requirement, doc)
    covered, count = set(), 0
    for path in sorted(glob.glob(os.path.join(here, "test_k3_*.py"))):
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_") and node.name != "test_INV_W2_k3_traceability_every_test_maps_to_exactly_one_known_requirement":
                ids = {
                    d.args[0].value for d in node.decorator_list
                    if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "vp"
                }
                assert len(ids) == 1 and ids <= set(known), (node.name, ids)
                assert node.name.startswith("test_" + next(iter(ids)).replace("-", "_") + "_"), node.name
                covered |= ids
                count += 1
    assert covered == set(known) and count > 0
