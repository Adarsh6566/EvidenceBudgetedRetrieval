"""Offline LLM foundation, part 3: strict JSON parsing, schema validation and mechanical grounding.

Scope id ``LLM-OFFLINE`` (see test_llm_core.py).
"""

import json

import pytest

import llm_support as S
from ebr.llm import grounding as G
from ebr.llm import types as T

IDS = {"region", "tier"}
TEXT = "# Alpha\n\n- Alpha is deployed to us-east.\n\n- The service tier of Alpha is tier-1.\n\n- Policy Audit lasts 2026-09-30."


def st(subject="Alpha", attribute="region", value="us-east", quote="Alpha is deployed to us-east."):
    return {"subject": subject, "attribute": attribute, "value": value, "quote": quote}


def response(*statements):
    return {"statements": list(statements)}


# --------------------------------------------------------------------------- parse_object


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_single_json_object_parses_and_surrounding_whitespace_is_allowed():
    assert G.parse_object('{"a": 1}') == {"a": 1} and G.parse_object('  \n{"a": "x"}\n ') == {"a": "x"}
    assert G.parse_object("{}") == {} and G.parse_object('{"nested": {"b": [1, 2, null, true]}}') == {"nested": {"b": [1, 2, None, True]}}
    assert G.parse_object('{"é": "ü"}') == {"é": "ü"}


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("text,code", [
    ("", "EMPTY"), ("   \n", "EMPTY"), ("Sure! {\"a\": 1}", "NOT_AN_OBJECT"), ("```json\n{\"a\": 1}\n```", "NOT_AN_OBJECT"),
    ("[1, 2]", "NOT_AN_OBJECT"), ("\"text\"", "NOT_AN_OBJECT"), ("42", "NOT_AN_OBJECT"), ("null", "NOT_AN_OBJECT"),
    ("{\"a\": 1} and then some prose", "INVALID_JSON"), ("{\"a\": 1}{\"b\": 2}", "INVALID_JSON"), ("{\"a\": 1,}", "INVALID_JSON"),
    ("{'a': 1}", "INVALID_JSON"), ("{\"a\": 1.5}", "INVALID_JSON"), ("{\"a\": NaN}", "INVALID_JSON"), ("{\"a\": Infinity}", "INVALID_JSON"),
    ("{\"a\": 1, \"a\": 2}", "INVALID_JSON"), ("{\"a\": }", "INVALID_JSON"), ("{\"a\": 1", "INVALID_JSON"), ("﻿{\"a\": 1}", "NOT_AN_OBJECT"),
])
def test_LLM_OFFLINE_anything_but_exactly_one_json_object_is_a_parse_error(text, code):
    with pytest.raises(T.ParseError) as info:
        G.parse_object(text)
    assert info.value.code == code and isinstance(info.value, T.LLMError)


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("value", [None, 5, b"{}", ["{}"], {"a": 1}])
def test_LLM_OFFLINE_a_non_text_response_is_a_parse_error(value):
    with pytest.raises(T.ParseError) as info:
        G.parse_object(value)
    assert info.value.code == "NOT_TEXT"


# --------------------------------------------------------------------------- whole_token


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_whole_token_matching_does_not_accept_a_value_glued_to_a_longer_token():
    assert G.whole_token("30", "lasts 30 days") and G.whole_token("us-east", "deployed to us-east.") and G.whole_token("Alpha", "Alpha is")
    assert not G.whole_token("30", "on 2026-09-30") and not G.whole_token("east", "us-east") and not G.whole_token("tier", "tier-1")
    assert not G.whole_token("Alp", "Alpha") and not G.whole_token("ha", "Alpha") and not G.whole_token("1", "tier_1") and not G.whole_token("1", "a1")
    assert G.whole_token("tier-1", "is tier-1,") and G.whole_token("a.b", "see a.b now") and not G.whole_token("a.b", "see aXb now")  # the needle is literal
    assert G.whole_token("x", "x") and G.whole_token("(x)", "see (x) here") and not G.whole_token("", "anything") and not G.whole_token("x", "")


# --------------------------------------------------------------------------- analysis


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_grounded_analysis_is_accepted_and_nulls_are_allowed():
    q = "What is the deployment region of Alpha?"
    assert G.validate_analysis({"subject": "Alpha", "attribute": "region"}, q, IDS) == ("Alpha", "region", [])
    assert G.validate_analysis({"subject": None, "attribute": "tier"}, q, IDS) == (None, "tier", [])
    assert G.validate_analysis({"subject": "Alpha", "attribute": None}, q, IDS) == ("Alpha", None, [])
    assert G.validate_analysis({"subject": None, "attribute": None}, q, IDS) == (None, None, [])
    assert G.validate_analysis({"subject": "region of Alpha", "attribute": "region"}, q, IDS)[0] == "region of Alpha"  # any exact span of the question


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_ungrounded_analysis_parts_are_rejected_with_their_reason():
    q = "What is the deployment region of Alpha?"
    assert G.validate_analysis({"subject": "Beta", "attribute": "region"}, q, IDS) == (None, "region", ["subject_not_in_question"])
    assert G.validate_analysis({"subject": "alpha", "attribute": "region"}, q, IDS) == (None, "region", ["subject_not_in_question"])  # case must match
    assert G.validate_analysis({"subject": "", "attribute": "region"}, q, IDS) == (None, "region", ["empty_field"])
    assert G.validate_analysis({"subject": "Alpha", "attribute": "colour"}, q, IDS) == ("Alpha", None, ["attribute_unknown"])
    assert G.validate_analysis({"subject": "Beta", "attribute": "colour"}, q, IDS) == (None, None, ["subject_not_in_question", "attribute_unknown"])
    assert G.validate_analysis({"subject": "Alpha", "attribute": ""}, q, IDS) == ("Alpha", None, ["attribute_unknown"])


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("obj", [
    {}, {"subject": "A"}, {"attribute": "region"}, {"subject": "A", "attribute": "region", "extra": 1}, {"subject": 5, "attribute": "region"},
    {"subject": "A", "attribute": 5}, {"subject": ["A"], "attribute": None}, {"subject": "A", "attribute": True}, {"statements": []}, [],
])
def test_LLM_OFFLINE_an_analysis_with_the_wrong_shape_is_a_schema_error(obj):
    with pytest.raises(T.ParseError) as info:
        G.validate_analysis(obj, "A question about A", IDS)
    assert info.value.code == "SCHEMA"


# --------------------------------------------------------------------------- statements


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_grounded_statements_are_kept_in_response_order():
    both = response(st(), st(attribute="tier", value="tier-1", quote="The service tier of Alpha is tier-1."))
    verified, rejected = G.validate_statements(both, TEXT, IDS)
    assert [(s.subject, s.attribute, s.value) for s in verified] == [("Alpha", "region", "us-east"), ("Alpha", "tier", "tier-1")] and rejected == []
    assert verified[0] == G.Statement("Alpha", "region", "us-east", "Alpha is deployed to us-east.")
    assert G.validate_statements(response(), TEXT, IDS) == ([], [])
    swapped = G.validate_statements(response(*reversed(both["statements"])), TEXT, IDS)[0]
    assert [s.attribute for s in swapped] == ["tier", "region"]


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_quote_that_is_not_an_exact_substring_of_the_chunk_is_rejected():
    for quote in ("Alpha is deployed to US-EAST.", "alpha is deployed to us-east.", "Alpha  is deployed to us-east.",
                  "Alpha is deployed to us-east. Extra words.", "Beta is deployed to us-east."):
        verified, rejected = G.validate_statements(response(st(quote=quote)), TEXT, IDS)
        assert verified == [] and rejected == [(0, "quote_not_in_text")], quote
    assert G.validate_statements(response(st(quote="Alpha is deployed to us-east")), "x Alpha is deployed to us-east y", IDS)[0] != []  # a partial sentence is fine if it IS in the text


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_value_the_quote_does_not_state_is_rejected():
    assert G.validate_statements(response(st(value="eu-west")), TEXT, IDS) == ([], [(0, "value_not_in_quote")])
    assert G.validate_statements(response(st(value="east")), TEXT, IDS) == ([], [(0, "value_not_in_quote")])  # a fragment of a token is not the value
    q = "Policy Audit lasts 2026-09-30."
    assert G.validate_statements(response(st(subject="Audit", attribute="tier", value="30", quote=q)), TEXT, IDS) == ([], [(0, "value_not_in_quote")])
    assert len(G.validate_statements(response(st(subject="Audit", attribute="tier", value="2026-09-30", quote=q)), TEXT, IDS)[0]) == 1
    assert G.validate_statements(response(st(value="us-east and more")), TEXT, IDS)[1] == [(0, "value_not_in_quote")]


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_subject_the_quote_does_not_name_is_rejected():
    assert G.validate_statements(response(st(subject="Beta")), TEXT, IDS) == ([], [(0, "subject_not_in_quote")])
    assert G.validate_statements(response(st(subject="Alp")), TEXT, IDS) == ([], [(0, "subject_not_in_quote")])
    assert G.validate_statements(response(st(subject="alpha")), TEXT, IDS) == ([], [(0, "subject_not_in_quote")])


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_unknown_attributes_empty_fields_and_duplicates_are_rejected_each_with_its_own_reason():
    cases = [(st(attribute="colour"), "attribute_unknown"), (st(attribute=""), "empty_field"), (st(subject=""), "empty_field"),
             (st(value=""), "empty_field"), (st(quote=""), "empty_field")]
    for item, reason in cases:
        assert G.validate_statements(response(item), TEXT, IDS) == ([], [(0, reason)]), item
    verified, rejected = G.validate_statements(response(st(), st(), st(subject="Beta"), st()), TEXT, IDS)
    assert len(verified) == 1 and rejected == [(1, "duplicate"), (2, "subject_not_in_quote"), (3, "duplicate")]
    mixed = G.validate_statements(response(st(value="nope"), st()), TEXT, IDS)
    assert len(mixed[0]) == 1 and mixed[1] == [(0, "value_not_in_quote")]  # one bad statement does not discard the good one
    assert set(r for _, r in rejected) <= set(G.REASONS) and set(G.REASONS) >= {"quote_not_in_text", "value_not_in_quote", "subject_not_in_quote"}


@pytest.mark.vp("LLM-OFFLINE")
@pytest.mark.parametrize("obj", [
    {}, {"statements": "none"}, {"statements": None}, {"statements": {}}, {"statements": [], "extra": 1}, {"stmts": []}, [],
    {"statements": [{"subject": "A"}]}, {"statements": [{**st(), "extra": 1}]}, {"statements": ["text"]}, {"statements": [None]},
    {"statements": [{**st(), "value": 5}]}, {"statements": [{**st(), "subject": None}]}, {"statements": [{**st(), "quote": ["x"]}]},
    {"statements": [{**st(), "attribute": True}]}, {"statements": [st(), {"subject": "A"}]},
])
def test_LLM_OFFLINE_a_response_with_the_wrong_shape_is_a_schema_error_not_a_grounding_rejection(obj):
    with pytest.raises(T.ParseError) as info:
        G.validate_statements(obj, TEXT, IDS)
    assert info.value.code == "SCHEMA"


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_parsing_and_grounding_compose_on_raw_model_text():
    raw = json.dumps(response(st(), st(value="made-up")))
    verified, rejected = G.validate_statements(G.parse_object(raw), TEXT, IDS)
    assert len(verified) == 1 and rejected == [(1, "value_not_in_quote")]
    with pytest.raises(T.ParseError):
        G.validate_statements(G.parse_object("```json\n" + raw + "\n```"), TEXT, IDS)
