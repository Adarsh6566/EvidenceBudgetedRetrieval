"""LLM layer refinement: exact subject matching, exact quote grounding, and shared components.

Scope id ``LLM-OFFLINE`` (see test_llm_core.py). These tests DOCUMENT deliberate strictness: nothing here is tolerated by accident and
nothing may be loosened without changing a test on purpose.
"""

import unicodedata

import pytest

import llm_support as S
import test_llm_parity as P
from ebr.llm import grounding as G
from ebr.llm import ledger as LE
from ebr.llm import roles as RO
from ebr.llm import systems as SY
from ebr.llm import types as T
from ebr.systems import policies as POL
from ebr.systems.index import Index

# --------------------------------------------------------------------------- exact subject matching


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_candidate_match_is_exact_equality_on_subject_and_attribute():
    c = POL.Candidate("c", 1, "Alpha is deployed to us-east.", "Alpha", "region", "us-east")
    assert c.match(POL.Analysis("Alpha", "region", None)) == 3
    assert c.match(POL.Analysis("Alpha", "tier", None)) == 2
    assert c.match(POL.Analysis("alpha", "region", None)) == 1  # case differs: subject does NOT match
    assert c.match(POL.Analysis("Alpha ", "region", None)) == 1  # trailing space: no match
    assert c.match(POL.Analysis("Alpha-1", "region", None)) == 1
    assert c.match(POL.Analysis("Alph", "region", None)) == 1  # no prefix or fuzzy matching
    assert c.match(POL.Analysis(None, None, None)) == 0


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_subject_whose_surface_form_differs_from_the_chunk_is_not_answered():
    chunks = [{"chunk_id": "c_1", "doc_id": "d_000000000000", "source": "docs", "header": "Alpha", "text": S.CHUNK}]
    for question, subject in [("What is the deployment region of alpha?", "alpha"), ("What is the deployment region of ALPHA?", "ALPHA")]:
        client, _, ledger = S.make_client({"analyse": lambda r, s=subject: S.dumps({"subject": s, "attribute": "region"}), "read": lambda r: S.GOOD_STATEMENTS})
        policy = SY.build_policies(Index(chunks), RO.LLMReader(client, S.ATTRS), RO.LLMAnalyzer(client, S.ATTRS))["hybrid-k3-suff"]
        out = policy.run(question)
        assert out.analysis.subject == subject and out.response_type == "abstain" and out.final_values == ()
        assert all(e.outcome == "ok" for e in ledger.entries())  # the model layer was healthy: this abstention is evidence-based
    client, _, _ = S.make_client({"analyse": lambda r: S.dumps({"subject": "Alpha", "attribute": "region"}), "read": lambda r: S.GOOD_STATEMENTS})
    exact = SY.build_policies(Index(chunks), RO.LLMReader(client, S.ATTRS), RO.LLMAnalyzer(client, S.ATTRS))["hybrid-k3-suff"].run("What is the deployment region of Alpha?")
    assert exact.response_type == "answer" and exact.final_values == ("us-east",)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_analyser_cannot_return_a_subject_that_is_not_written_in_the_question():
    question = "What is the deployment region of Alpha?"
    for subject in ("alpha", "Alpha Service", "ALPHA", "Alpha "):
        client, _, ledger = S.make_client({"analyse": lambda r, s=subject: S.dumps({"subject": s, "attribute": "region"})})
        out = RO.LLMAnalyzer(client, S.ATTRS).analyse(question)
        assert out.subject is None and ledger.entries()[0].outcome == "grounding_error", subject
    # a fragment of a written name is rejected too (see the whole-name tests below)
    client, _, ledger = S.make_client({"analyse": lambda r: S.dumps({"subject": "Alph", "attribute": "region"})})
    fragment = RO.LLMAnalyzer(client, S.ATTRS).analyse(question)
    assert fragment.subject is None and ledger.entries()[0].outcome == "grounding_error"


def subject_result(question, subject):
    client, _, ledger = S.make_client({"analyse": lambda r: S.dumps({"subject": subject, "attribute": "region"})})
    out = RO.LLMAnalyzer(client, S.ATTRS).analyse(question)
    return out.subject, ledger.entries()[0].outcome, ledger.entries()[0].detail


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_analyser_subject_must_be_a_complete_name_occurrence_in_the_question():
    q = "What is the deployment region of Alpha?"
    assert subject_result(q, "Alpha") == ("Alpha", "ok", "")  # complete name
    for fragment in ("Alph", "lpha", "Alp", "pha"):  # partial names
        assert subject_result(q, fragment) == (None, "grounding_error", "subject_not_in_question"), fragment
    # embedded inside longer words, digits, underscores or hyphenated names
    for question, subject in [("What is the region of Alphabet?", "Alpha"), ("What is the region of MegaAlpha?", "Alpha"),
                              ("What is the region of Alpha2?", "Alpha"), ("What is the region of Alpha_core?", "Alpha"),
                              ("What is the region of Alpha-core?", "Alpha"), ("What is the region of pre-Alpha?", "Alpha"),
                              ("What is the region of Alphas?", "Alpha")]:
        assert subject_result(question, subject)[1] == "grounding_error", (question, subject)
    # punctuation boundaries are fine
    for question, subject in [("Alpha: what region?", "Alpha"), ("What is the region of (Alpha)?", "Alpha"), ("Region of Alpha, please.", "Alpha"),
                              ("Region of 'Alpha'?", "Alpha"), ("Region of Alpha.", "Alpha"), ("Region of Alpha/Beta?", "Alpha"),
                              ("Region of Alpha-1?", "Alpha-1")]:
        assert subject_result(question, subject) == (subject, "ok", ""), (question, subject)
    # a hyphen or digit that belongs to the name is part of it; the shorter prefix is not a complete occurrence
    assert subject_result("Region of Alpha-1?", "Alpha")[1] == "grounding_error"


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_multiword_entity_names_must_be_complete_and_exactly_spaced():
    q = "What is the region of Payment Gateway Core?"
    assert subject_result(q, "Payment Gateway Core") == ("Payment Gateway Core", "ok", "")
    assert subject_result(q, "Payment Gateway") == ("Payment Gateway", "ok", "")  # a complete word-bounded sequence of the question
    assert subject_result(q, "Payment Gate")[1] == "grounding_error"  # last word cut
    assert subject_result(q, "ayment Gateway")[1] == "grounding_error"  # first word cut
    assert subject_result(q, "Payment  Gateway")[1] == "grounding_error"  # spacing changed
    assert subject_result(q, "Gateway Payment")[1] == "grounding_error"  # order changed
    assert subject_result("Region of Payment Gateway-2?", "Payment Gateway")[1] == "grounding_error"
    assert subject_result("Region of Payment Gateway 2?", "Payment Gateway") == ("Payment Gateway", "ok", "")


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_subject_grounding_is_case_exact_so_the_returned_string_is_always_the_written_one():
    q = "What is the deployment region of Alpha?"
    for variant in ("alpha", "ALPHA", "aLPHA"):
        assert subject_result(q, variant)[0] is None
    assert subject_result(q, "Alpha")[0] == "Alpha"  # the exact string used for candidate matching
    assert POL.Candidate("c", 1, "Alpha is deployed to us-east.", "Alpha", "region", "us-east").match(POL.Analysis("Alpha", "region", None)) == 3


# --------------------------------------------------------------------------- exact quote grounding

TEXT = "Alpha is deployed to us-east.  The tier\tof Alpha is tier-1.\nIt’s “fine” — really."


def quote_status(quote, text=TEXT, subject="Alpha", value="us-east"):
    obj = {"statements": [{"subject": subject, "attribute": "region", "value": value, "quote": quote}]}
    verified, rejected = G.validate_statements(obj, text, {"region"})
    return "accepted" if verified else rejected[0][1]


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_quote_must_be_an_exact_substring_of_the_chunk_text():
    assert quote_status("Alpha is deployed to us-east.") == "accepted"
    assert quote_status("Alpha is deployed to us-east.  ") == "accepted"  # surrounding whitespace that exists in the text is a real substring
    assert quote_status("Alpha is deployed to us-east") == "accepted"  # dropping trailing punctuation still leaves a substring
    assert quote_status("alpha is deployed to us-east.") == "quote_not_in_text"  # case
    assert quote_status("Alpha is deployed to us-east!") == "quote_not_in_text"  # changed punctuation
    assert quote_status("Alpha is deployed to us-east.,") == "quote_not_in_text"  # added punctuation
    assert quote_status("Alpha is deployed to  us-east.") == "quote_not_in_text"  # added space
    assert quote_status("Alpha is deployed  to us-east.") == "quote_not_in_text"


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_whitespace_differences_are_never_normalised():
    # the text has a DOUBLE space after the first sentence and a TAB inside the second
    assert quote_status("Alpha is deployed to us-east. The tier of Alpha is tier-1.", value="us-east") == "quote_not_in_text"  # one space for two
    assert quote_status("The tier of Alpha is tier-1.", value="tier-1") == "quote_not_in_text"  # space for tab
    assert quote_status("The tier\tof Alpha is tier-1.", value="tier-1") == "accepted"  # the tab as written
    assert quote_status("The tier\nof Alpha is tier-1.", value="tier-1") == "quote_not_in_text"  # newline for tab
    assert quote_status("Alpha is deployed to us-east.") == "quote_not_in_text"  # no-break space for space
    assert quote_status("Alpha is deployed to us-east.​") == "quote_not_in_text"  # zero-width space


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_typographic_punctuation_and_unicode_forms_are_never_normalised():
    assert quote_status("It’s “fine” — really.", subject="fine", value="really") == "accepted"  # as written
    assert quote_status("It's “fine” — really.", subject="fine", value="really") == "quote_not_in_text"  # straight apostrophe
    assert quote_status("It’s \"fine\" — really.", subject="fine", value="really") == "quote_not_in_text"  # straight double quotes
    assert quote_status("It’s “fine” - really.", subject="fine", value="really") == "quote_not_in_text"  # hyphen for em dash
    assert quote_status("It’s “fine” – really.", subject="fine", value="really") == "quote_not_in_text"  # en dash for em dash
    nfc = "Café is deployed to us-east."
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfc != nfd
    assert quote_status(nfc, text=nfc, subject="Café") == "accepted"
    assert quote_status(nfd, text=nfc, subject=unicodedata.normalize("NFD", "Café")) == "quote_not_in_text"  # canonical equivalence is not equality


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_subject_and_value_must_also_appear_as_whole_tokens_in_the_quote():
    assert quote_status("Alpha is deployed to us-east.", subject="Alp") == "subject_not_in_quote"
    assert quote_status("Alpha is deployed to us-east.", value="us") == "value_not_in_quote"  # glued to '-east'
    assert quote_status("Alpha is deployed to us-east.", value="east") == "value_not_in_quote"
    assert quote_status("Alpha is deployed to us-east.", subject="alpha") == "subject_not_in_quote"  # case


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_a_quote_rejected_for_whitespace_surfaces_as_a_grounding_error_in_the_reader():
    reader_text = "Alpha is deployed to us-east.  Beta is deployed to eu-west."
    payload = S.statements(("Alpha", "region", "us-east", "Alpha is deployed to us-east. Beta is deployed to eu-west."))
    client, _, ledger = S.make_client({"read": lambda r: payload})
    assert RO.LLMReader(client, S.ATTRS).candidates("c", 1, reader_text) == []
    entry = ledger.entries()[0]
    assert (entry.outcome, entry.accepted, entry.rejected, entry.detail) == ("grounding_error", 0, 1, "quote_not_in_text")


# --------------------------------------------------------------------------- shared components inside an LLM experiment


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_every_policy_of_a_snapshot_shares_the_same_analyser_reader_prompts_model_configuration_and_cache():
    rig = P.Rig()
    for key, policies in rig.policies.items():
        assert set(policies) == {"bm25-k3", "hybrid-k3", "hybrid-k3-suff", "hybrid-k7-suff", "budgeted"}
        reader, analyser = rig.readers[key], rig.analysers[key]
        client = reader.client
        assert analyser.client is client  # one client: one provider, one configuration, one cache, one ledger
        assert client.provider is rig.providers[key] and client.cache is rig.cache and client.ledger is rig.ledger
        assert client.provider.config == P.config_for(key)
        for policy in policies.values():
            assert policy.reader is reader and policy.analyzer is analyser  # the same objects, not equal copies
        assert analyser.template is not reader.template
        assert analyser.attributes is not None and analyser.attributes == reader.attributes
        assert (analyser.temperature_milli, reader.temperature_milli) == (0, 0)
    templates = {(a.template.name, a.template.sha256) for a in rig.analysers.values()} | {(r.template.name, r.template.sha256) for r in rig.readers.values()}
    assert sorted(name for name, _ in templates) == ["analyse.v1", "read.v1"]  # one prompt per role across the whole experiment
    assert len({id(r.attributes) for r in rig.readers.values()}) <= len(rig.readers)


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_build_policies_hands_the_identical_collaborators_to_all_five_policies():
    client, _, _ = S.make_client({"analyse": lambda r: S.dumps({"subject": None, "attribute": None}), "read": lambda r: S.dumps({"statements": []})})
    reader, analyser = RO.LLMReader(client, S.ATTRS), RO.LLMAnalyzer(client, S.ATTRS)
    policies = SY.build_policies(Index([{"chunk_id": "c_1", "doc_id": "d_0", "source": "docs", "header": "Alpha", "text": S.CHUNK}]), reader, analyser)
    assert len(policies) == 5
    assert {id(p.reader) for p in policies.values()} == {id(reader)} and {id(p.analyzer) for p in policies.values()} == {id(analyser)}
    assert {id(p.index) for p in policies.values()} == {id(next(iter(policies.values())).index)}


@pytest.mark.vp("LLM-OFFLINE")
def test_LLM_OFFLINE_the_shared_cache_serves_a_second_policy_without_a_second_model_call():
    chunks = [{"chunk_id": "c_1", "doc_id": "d_0", "source": "docs", "header": "Alpha", "text": S.CHUNK}]
    client, provider, ledger = S.make_client({"analyse": lambda r: S.dumps({"subject": "Alpha", "attribute": "region"}), "read": lambda r: S.GOOD_STATEMENTS})
    policies = SY.build_policies(Index(chunks), RO.LLMReader(client, S.ATTRS), RO.LLMAnalyzer(client, S.ATTRS))
    policies["hybrid-k3-suff"].run("What is the deployment region of Alpha?")
    calls_after_first = provider.calls
    policies["hybrid-k7-suff"].run("What is the deployment region of Alpha?")
    assert provider.calls == calls_after_first  # same question, same chunk text: answered from the shared cache
    assert LE.run_is_clean(ledger.entries()) and any(e.cache_hit for e in ledger.entries())
