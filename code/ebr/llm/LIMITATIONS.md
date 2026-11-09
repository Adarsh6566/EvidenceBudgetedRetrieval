# LLM layer: experiment limitations

Every report built on `ebr.llm` must carry these statements. They are also available as constants in `limitations.py`.

## 1. Analyser architecture differs between system families

Analyser architecture differs between the deterministic and the LLM system families. The deterministic analyser is corpus-aware: it finds the question's subject by looking it up among the corpus's entity names, so it can abstain after a single call when the subject is unknown to the corpus. The LLM analyser is query-only: it sees only the question text, copies the subject from it, and the subject is matched against retrieved candidates afterwards, so an unknown subject is discovered only by spending retrieval budget. Results of the two families are therefore not directly comparable on abstention behaviour or cost; any comparison must state this difference. Neither implementation is changed to hide it.

| | Deterministic `QueryAnalyzer` | `LLMAnalyzer` |
|---|---|---|
| Input | question and corpus entity names | question only |
| Unknown subject | detected up front, one-call abstention | detected after retrieval, budget is spent |
| Attribute | cue lexicon, token-overlap fallback | model, from independent descriptions (`vocabulary.py`) |

## 2. Shared components inside an LLM experiment

Within one LLM experiment, all retrieval policies must share exactly the same analyser, reader, prompts, model configuration and response cache (the same objects, not equal copies).

## 3. Failures are not abstentions

Model-layer failures (parse_error, provider_error, grounding_error, empty_response) are reported separately and are never counted as evidence-based abstentions.

## Matching and grounding are deliberately strict

Subject matching is exact (no fuzzy matching; `Candidate.match` is unchanged). Quotes must be exact substrings of the chunk text, so whitespace and punctuation differences are rejected.
