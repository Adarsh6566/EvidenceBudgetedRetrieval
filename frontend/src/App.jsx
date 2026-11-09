import { useCallback, useEffect, useRef, useState } from 'react'
import { addDocument, ask, deleteDocument, getHealth, listDocuments } from './api.js'

const POLICIES = [
  { id: 'hybrid-k3-suff', label: 'hybrid-k3-suff', note: 'one retrieval round of 3 chunks (default)' },
  { id: 'budgeted', label: 'budgeted', note: 'retrieves 1, then 3, then 7 chunks only if needed' },
]

export const CATEGORY = {
  no_evidence: { title: 'No evidence', tone: 'neutral', hint: 'The documents do not state this. Evidence-based abstention.' },
  conflicting_evidence: { title: 'Conflicting evidence', tone: 'warn', hint: 'Retrieved statements disagree. Evidence-based abstention.' },
  unrecognised_question: { title: 'Question not recognised', tone: 'neutral', hint: 'No known entity or attribute was found in the question.' },
  model_failure: { title: 'Model failure', tone: 'bad', hint: 'A model call failed, so absence of evidence is NOT established.' },
}

const short = (value, n = 10) => (value ? String(value).slice(0, n) : '')
const ms = (value) => (value >= 1000 ? `${(value / 1000).toFixed(1)} s` : `${value} ms`)

export function Header({ health, error }) {
  const ok = health && health.status === 'ok'
  const outdated = health && !health.api_version // servers from before the Day 5 hardening do not report a version
  const dotClass = !health ? 'dot off' : ok ? 'dot on' : 'dot warn'
  return (
    <header className="top">
      <div>
        <h1>Evidence-Budgeted Retrieval</h1>
        <p className="muted">Fact lookup over your documents, with verified citations and honest abstention.</p>
      </div>
      <div className="status" aria-live="polite">
        <span className={dotClass} />
        {error ? (
          <span>API unreachable</span>
        ) : health ? (
          <span>
            {ok ? 'Ready' : 'Degraded'}
            {health.model && health.model.model_id ? <> · {health.model.model_id}</> : null}
            {' · '}
            {health.documents} doc{health.documents === 1 ? '' : 's'}
            {health.corpus_version && health.corpus_version !== 'empty' ? <> · corpus {short(health.corpus_version, 8)}</> : null}
          </span>
        ) : (
          <span>Connecting…</span>
        )}
      </div>
      {outdated && <p className="note error banner">This backend is an old, unhardened version. Stop it and start the current one (see docs/DEMO.md).</p>}
    </header>
  )
}

function DocumentForm({ onAdded, count }) {
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState(null)
  const previousCount = useRef(count)
  useEffect(() => {
    // "Added X" must not linger after documents were removed.
    if (count < previousCount.current) setMessage(null)
    previousCount.current = count
  }, [count])

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setMessage(null)
    try {
      const result = await addDocument(title.trim(), text)
      setMessage({ kind: 'ok', text: result.created ? `Added “${result.title}” (${result.chunks} chunk${result.chunks === 1 ? '' : 's'}).` : 'That document was already ingested; nothing changed.' })
      if (result.created) {
        setTitle('')
        setText('')
      }
      onAdded()
    } catch (error) {
      setMessage({ kind: 'error', text: error.message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <form onSubmit={submit} className="stack">
      <label>
        Title
        <input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Orion Gateway" maxLength={200} required />
      </label>
      <label>
        Text
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={7}
          placeholder={'One statement per paragraph, naming the entity:\n\nThe deployment region of Orion Gateway is eu-central.'}
          required
        />
      </label>
      <button type="submit" disabled={busy || !title.trim() || !text.trim()}>
        {busy ? 'Adding…' : 'Add document'}
      </button>
      {message && <p className={`note ${message.kind}`}>{message.text}</p>}
    </form>
  )
}

function DocumentList({ documents, onDelete }) {
  if (!documents) return <p className="muted">Loading…</p>
  if (documents.length === 0) return <p className="muted">No documents yet. Add one above to start asking questions.</p>
  return (
    <ul className="docs">
      {documents.map((doc) => (
        <li key={doc.doc_id}>
          <div>
            <strong>{doc.title}</strong>
            <div className="muted small">
              {doc.chunks} chunk{doc.chunks === 1 ? '' : 's'} · {doc.source} · {doc.visible_date} · <code>{doc.doc_id}</code>
            </div>
          </div>
          <button className="link" onClick={() => onDelete(doc)} aria-label={`Remove ${doc.title}`}>
            Remove
          </button>
        </li>
      ))}
    </ul>
  )
}

function Highlighted({ text, quote }) {
  const at = quote ? text.indexOf(quote) : -1
  if (at < 0) return <>{text}</>
  return (
    <>
      {text.slice(0, at)}
      <mark>{quote}</mark>
      {text.slice(at + quote.length)}
    </>
  )
}

function Citation({ citation, index, removed }) {
  return (
    <li className="citation">
      <div className="row between">
        <strong>
          [{index + 1}] {citation.title}
        </strong>
        <span className="row">
          {removed && <span className="badge warn">source document removed</span>}
          <span className={`badge ${citation.quote_verified ? 'good' : 'bad'}`}>{citation.quote_verified ? '✓ quote verified in source' : '✗ quote NOT found'}</span>
        </span>
      </div>
      <div className="muted small">
        {citation.header} · <code>{citation.chunk_id}</code>
      </div>
      <blockquote>“{citation.quote}”</blockquote>
      <details>
        <summary>Source chunk</summary>
        <pre className="chunk">
          <Highlighted text={citation.chunk_text} quote={citation.quote} />
        </pre>
      </details>
    </li>
  )
}

export function Result({ result, roundTripMs, currentCorpus = null, documents = null }) {
  // An answer describes the corpus it was produced from. If the documents have changed since, say so instead of presenting it as current.
  const stale = Boolean(currentCorpus) && currentCorpus !== result.corpus_version
  const liveDocIds = documents ? new Set(documents.map((d) => d.doc_id)) : null
  const answered = result.response_type === 'answer'
  const abstention = result.abstention
  const info = abstention ? CATEGORY[abstention.category] || { title: abstention.category, tone: 'neutral', hint: '' } : null
  const usage = result.usage
  const failureCalls = result.failures ? result.failures.calls : []
  return (
    <section className={`card result${stale ? ' stale' : ''}`} aria-label="Result">
      {stale && (
        <p className="note warn" data-testid="stale-banner">
          Out of date: the documents changed after this answer was produced (corpus {short(result.corpus_version, 8)} → {currentCorpus === 'empty' ? 'no documents' : short(currentCorpus, 8)}). The stored record is kept, but ask again to get an answer for the current documents.
        </p>
      )}
      <div className="row between">
        <span className={`badge big ${answered ? 'good' : info.tone}`}>{answered ? 'Answer' : `Abstained · ${info.title}`}</span>
        <span className="muted small">
          query #{result.query_id} · {result.policy}
        </span>
      </div>

      {answered ? (
        <>
          <p className="answer">{result.values.join(', ')}</p>
          <p className="muted">{result.answer_text}</p>
        </>
      ) : (
        <>
          <p className={abstention.evidence_based ? 'note ok' : 'note error'} data-testid="evidence-label">
            {abstention.evidence_based ? 'Evidence-based abstention: the model layer ran cleanly and the documents do not support an answer.' : 'NOT an evidence-based abstention: a model call failed, so nothing here shows the answer is absent from the documents.'}
          </p>
          <p className="reason">{abstention.reason}</p>
          <p className="muted small">{info.hint}</p>
        </>
      )}

      {result.warnings.map((warning) => (
        <p key={warning} className="note warn">
          {warning}
        </p>
      ))}

      {answered && (
        <>
          <h3>Citations</h3>
          <ol className="citations">
            {result.citations.map((c, i) => (
              <Citation key={`${c.chunk_id}-${i}`} citation={c} index={i} removed={liveDocIds !== null && !liveDocIds.has(c.doc_id)} />
            ))}
          </ol>
        </>
      )}

      {failureCalls.length > 0 && (
        <>
          <h3>Model failures</h3>
          <ul className="failures">
            {failureCalls.map((f, i) => (
              <li key={i}>
                <span className="badge bad">{f.outcome}</span> {f.role}
                {f.detail ? <> · <code>{f.detail}</code></> : null}
                {f.rejected ? <> · {f.accepted} accepted, {f.rejected} rejected</> : null}
              </li>
            ))}
          </ul>
        </>
      )}

      <h3>How it was answered</h3>
      <dl className="facts">
        <div>
          <dt>Understood as</dt>
          <dd>
            {result.analysis.subject || <em>no entity</em>} · {result.analysis.attribute || <em>no attribute</em>}
          </dd>
        </div>
        <div>
          <dt>Retrieval</dt>
          <dd>
            {result.retrieval.map((r, i) => (
              <span key={i} className="pill">
                round {i + 1}: top {r.k} ({r.mode}) → {r.chunk_ids.length} chunk{r.chunk_ids.length === 1 ? '' : 's'}
              </span>
            ))}
            <span className="muted small"> {result.evidence_considered.length} distinct chunk{result.evidence_considered.length === 1 ? '' : 's'} read</span>
          </dd>
        </div>
        <div>
          <dt>Model calls</dt>
          <dd>
            {usage.model_calls} total · {usage.provider_calls} to the model · {usage.cache_hits} from cache
          </dd>
        </div>
        <div>
          <dt>Tokens</dt>
          <dd>
            {usage.input_tokens} in · {usage.output_tokens} out
          </dd>
        </div>
        <div>
          <dt>Latency</dt>
          <dd>
            model {ms(usage.provider_latency_ms)} · server {ms(usage.wall_ms)} · round trip {ms(roundTripMs)}
          </dd>
        </div>
        <div>
          <dt>Model</dt>
          <dd>
            {result.model.model_id} · think {result.model.params.think} · ctx {result.model.params.num_ctx}
          </dd>
        </div>
        <div>
          <dt>Corpus</dt>
          <dd>
            <code>{short(result.corpus_version, 12)}</code>
          </dd>
        </div>
      </dl>

      {result.evidence_considered.length > 0 && (
        <details>
          <summary>Evidence considered ({result.evidence_considered.length})</summary>
          <ul className="considered">
            {result.evidence_considered.map((c) => (
              <li key={c.chunk_id}>
                <strong>{c.title}</strong> <span className="muted small">{c.chunk_id}</span>
                <pre className="chunk">{c.chunk_text}</pre>
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  )
}

function Ask({ disabled, onAsked, corpusVersion, documents }) {
  const [question, setQuestion] = useState('')
  const [policy, setPolicy] = useState(POLICIES[0].id)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)
  const [result, setResult] = useState(null)
  const [roundTrip, setRoundTrip] = useState(0)

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setError(null)
    const started = performance.now()
    try {
      const response = await ask(question.trim(), policy)
      setRoundTrip(Math.round(performance.now() - started))
      setResult(response)
      onAsked()
    } catch (e) {
      setError(e.message)
      setResult(null)
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <form onSubmit={submit} className="stack">
        <label>
          Question
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="e.g. What is the deployment region of Orion Gateway?"
            maxLength={1000}
            required
          />
        </label>
        <fieldset>
          <legend>Policy</legend>
          <div className="row">
            {POLICIES.map((p) => (
              <label key={p.id} className="radio">
                <input type="radio" name="policy" value={p.id} checked={policy === p.id} onChange={() => setPolicy(p.id)} />
                <span>
                  <strong>{p.label}</strong>
                  <span className="muted small"> {p.note}</span>
                </span>
              </label>
            ))}
          </div>
        </fieldset>
        <button type="submit" disabled={busy || disabled || !question.trim()}>
          {busy ? 'Asking the local model…' : 'Ask'}
        </button>
        {disabled && <p className="note warn">{disabled}</p>}
      </form>
      {busy && <p className="muted busy">Running retrieval and reading chunks with the local model. The first question after startup can take longer while the model loads.</p>}
      {error && <p className="note error">{error}</p>}
      {result && !busy && <Result result={result} roundTripMs={roundTrip} currentCorpus={corpusVersion} documents={documents} />}
    </>
  )
}

export default function App() {
  const [health, setHealth] = useState(null)
  const [healthError, setHealthError] = useState(false)
  const [documents, setDocuments] = useState(null)
  const [listError, setListError] = useState(null)

  const refresh = useCallback(async () => {
    try {
      const [h, d] = await Promise.all([getHealth(), listDocuments()])
      setHealth(h)
      setHealthError(false)
      setDocuments(d.documents)
      setListError(null)
    } catch (error) {
      setHealthError(true)
      setListError(error.message)
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  async function remove(doc) {
    if (!window.confirm(`Remove “${doc.title}”? Past answers keep their stored citations.`)) return
    try {
      await deleteDocument(doc.doc_id)
    } catch (error) {
      setListError(error.message)
    }
    refresh()
  }

  const blocked = healthError
    ? 'The API is not reachable.'
    : health && !health.provider_enabled
      ? 'No language model is configured on the server (set EBR_OLLAMA_ENABLE=1 and EBR_OLLAMA_MODEL).'
      : health && health.documents === 0
        ? 'Add a document first.'
        : null

  return (
    <div className="page">
      <Header health={health} error={healthError} />
      {listError && <p className="note error">{listError}</p>}
      <main className="grid">
        <section className="card">
          <h2>Documents</h2>
          <DocumentForm onAdded={refresh} count={documents ? documents.length : 0} />
          <h3>Ingested</h3>
          <DocumentList documents={documents} onDelete={remove} />
        </section>
        <section className="card">
          <h2>Ask a question</h2>
          <p className="muted small">Answers are looked up as facts: the question must name an entity and one of the known attributes (region, tier, owner team, …).</p>
          <Ask disabled={blocked} onAsked={refresh} corpusVersion={health ? health.corpus_version : null} documents={documents} />
        </section>
      </main>
      <footer className="muted small">Local only · model runs on this machine through Ollama · every answer is stored with its corpus version and evidence.</footer>
    </div>
  )
}
