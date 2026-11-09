// Essential frontend tests (Vitest, no DOM needed: components are rendered to static HTML).
// They cover what must never go wrong in the UI: failures presented as evidence-based abstentions, unverified citations shown as verified,
// and API errors shown as something other than the server's message.
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Header, Result } from './App.jsx'
import { ApiError, ask, listDocuments } from './api.js'

const base = {
  query_id: 7,
  question: 'q',
  policy: 'hybrid-k3-suff',
  values: [],
  answer_text: null,
  citations: [],
  warnings: [],
  analysis: { subject: 'Orion Gateway', attribute: 'region' },
  retrieval: [{ query: 'q', k: 3, mode: 'hybrid', chunk_ids: ['c_1', 'c_2'] }],
  evidence_considered: [],
  usage: { model_calls: 3, provider_calls: 2, cache_hits: 1, input_tokens: 900, output_tokens: 100, provider_latency_ms: 4200, wall_ms: 4300 },
  failures: { counts: { parse_error: 0, provider_error: 0, grounding_error: 0, empty_response: 0 }, calls: [] },
  corpus_version: 'abcdef0123456789',
  model: { model_id: 'qwen3:8b', params: { think: 'off', num_ctx: 4096 } },
}

const html = (overrides) => renderToStaticMarkup(<Result result={{ ...base, ...overrides }} roundTripMs={4400} />)

describe('Result', () => {
  it('shows a model failure as NOT evidence-based, with the failed calls', () => {
    const out = html({
      response_type: 'abstain',
      abstention: { category: 'model_failure', evidence_based: false, reason: 'The model layer did not complete cleanly (1 parse_error).', decisions: [] },
      failures: { counts: { ...base.failures.counts, parse_error: 1 }, calls: [{ role: 'read', outcome: 'parse_error', detail: 'SCHEMA', finish_reason: 'stop', accepted: 0, rejected: 0 }] },
    })
    expect(out).toContain('Model failure')
    expect(out).toContain('NOT an evidence-based abstention')
    expect(out).not.toContain('Evidence-based abstention:')
    expect(out).toContain('parse_error')
    expect(out).toContain('SCHEMA')
  })

  it('shows a clean no-evidence abstention as evidence-based', () => {
    const out = html({
      response_type: 'abstain',
      abstention: { category: 'no_evidence', evidence_based: true, reason: 'The retrieved documents do not state the asked attribute.', decisions: [] },
    })
    expect(out).toContain('No evidence')
    expect(out).toContain('Evidence-based abstention:')
    expect(out).not.toContain('NOT an evidence-based abstention')
  })

  it('shows an answer with its verified citation, the highlighted source quote, usage and latency', () => {
    const out = html({
      response_type: 'answer',
      values: ['eu-central'],
      answer_text: 'The deployment region of Orion Gateway is eu-central.',
      abstention: null,
      citations: [{ chunk_id: 'c_1', doc_id: 'd_1', title: 'Orion Gateway', header: 'Orion Gateway | Last updated: 2026-11-01', source: 'docs',
        quote: 'The deployment region of Orion Gateway is eu-central.', quote_verified: true,
        chunk_text: 'Intro. The deployment region of Orion Gateway is eu-central. End.' }],
    })
    expect(out).toContain('eu-central')
    expect(out).toContain('quote verified in source')
    expect(out).toContain('<mark>The deployment region of Orion Gateway is eu-central.</mark>')
    expect(out).toContain('2 to the model')
    expect(out).toContain('4.2 s')
    expect(out).toContain('top 3')
  })

  it('never shows an unverified quote as verified', () => {
    const out = html({
      response_type: 'answer',
      values: ['x'],
      answer_text: 'x',
      abstention: null,
      citations: [{ chunk_id: 'c_1', doc_id: 'd_1', title: 'T', header: 'H', source: 'docs', quote: 'not in chunk', quote_verified: false, chunk_text: 'something else' }],
    })
    expect(out).toContain('quote NOT found')
    expect(out).not.toContain('quote verified in source')
  })

  it('shows a warning when an answer was produced despite discarded model output', () => {
    const out = html({ response_type: 'answer', values: ['a'], answer_text: 'a', abstention: null, citations: [], warnings: ['Some model output in this run failed verification.'] })
    expect(out).toContain('failed verification')
  })
})

describe('stale answers', () => {
  const answered = {
    response_type: 'answer', values: ['eu-central'], answer_text: 'The deployment region of Orion Gateway is eu-central.', abstention: null,
    citations: [{ chunk_id: 'c_1', doc_id: 'd_1', title: 'Orion Gateway', header: 'H', source: 'docs', quote: 'q', quote_verified: true, chunk_text: 'q' }],
  }
  const render = (props) => renderToStaticMarkup(<Result result={{ ...base, ...answered }} roundTripMs={1} {...props} />)

  it('is not marked stale while the corpus is unchanged', () => {
    const out = render({ currentCorpus: base.corpus_version, documents: [{ doc_id: 'd_1' }] })
    expect(out).not.toContain('stale-banner')
    expect(out).not.toContain('source document removed')
    expect(out).not.toContain('result stale')
  })

  it('is marked out of date, and says the source was removed, after the document is deleted', () => {
    const out = render({ currentCorpus: 'empty', documents: [] })
    expect(out).toContain('stale-banner')
    expect(out).toContain('Out of date')
    expect(out).toContain('no documents')
    expect(out).toContain('source document removed')
    expect(out).toContain('result stale')
  })

  it('is marked out of date when other documents changed, but its own source is still present', () => {
    const out = render({ currentCorpus: 'ffff0000ffff0000', documents: [{ doc_id: 'd_1' }, { doc_id: 'd_2' }] })
    expect(out).toContain('Out of date')
    expect(out).not.toContain('source document removed')
  })
})

describe('Header', () => {
  const html = (health) => renderToStaticMarkup(<Header health={health} error={false} />)

  it('warns when the backend is an old unhardened version', () => {
    expect(html({ status: 'ok', documents: 0, corpus_version: 'empty', model: {} })).toContain('old, unhardened')
  })

  it('shows no warning for a current backend', () => {
    expect(html({ status: 'ok', api_version: '0.2.0', documents: 1, corpus_version: 'abc', model: { model_id: 'qwen3:8b' } })).not.toContain('old, unhardened')
  })
})

describe('api client', () => {
  afterEach(() => vi.unstubAllGlobals())

  const respond = (status, body) => vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body })

  it('turns the server error shape into an ApiError with the server message', async () => {
    vi.stubGlobal('fetch', respond(409, { detail: { code: 'empty_corpus', message: 'no documents have been ingested' } }))
    await expect(ask('q', 'budgeted')).rejects.toMatchObject({ status: 409, code: 'empty_corpus', message: 'no documents have been ingested' })
  })

  it('formats validation errors without leaking anything else', async () => {
    vi.stubGlobal('fetch', respond(422, { detail: [{ loc: ['body', 'title'], msg: 'String should have at least 1 character', type: 'string_too_short' }] }))
    await expect(listDocuments()).rejects.toMatchObject({ status: 422, message: 'title: String should have at least 1 character' })
  })

  it('reports an unreachable backend clearly', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    const error = await listDocuments().catch((e) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error.code).toBe('unreachable')
    expect(error.message).toContain('Is the backend running?')
  })

  it('sends the question and policy to the same-origin /api path', async () => {
    const fetchMock = respond(200, { ok: true })
    vi.stubGlobal('fetch', fetchMock)
    await ask('What is X?', 'hybrid-k3-suff')
    expect(fetchMock).toHaveBeenCalledWith('/api/query', expect.objectContaining({ method: 'POST', body: JSON.stringify({ question: 'What is X?', policy: 'hybrid-k3-suff' }) }))
  })
})
