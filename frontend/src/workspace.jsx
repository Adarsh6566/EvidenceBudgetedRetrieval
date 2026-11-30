import { useCallback, useEffect, useRef, useState } from 'react'
import { addDocument, ask, clearQueries, deleteDocument, deleteQuery, getQuery, getStatus, listDocuments, listQueries } from './api.js'
import { ago, daysLeft, describeError, queueLine, RETENTION_DAYS, waitText } from './flow.js'
import { useCountdown } from './hooks.js'
import { CATEGORY, Header, Result } from './results.jsx'

const POLICIES = [
  { id: 'hybrid-k3-suff', label: 'hybrid-k3-suff', note: 'one retrieval round of 3 chunks (default)' },
  { id: 'budgeted', label: 'budgeted', note: 'retrieves 1, then 3, then 7 chunks only if needed' },
]
const MAX_TEXT = 200000

// ----------------------------------------------------------------------------------------------------------------------------- shared pieces

export function Dialog({ title, children, onClose }) {
  const ref = useRef(null)
  useEffect(() => {
    const first = ref.current && ref.current.querySelector('button, input')
    if (first) first.focus()
    const onKey = (event) => event.key === 'Escape' && onClose()
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="overlay" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
      <div className="dialog card" role="dialog" aria-modal="true" aria-label={title} ref={ref}>
        <h2>{title}</h2>
        {children}
      </div>
    </div>
  )
}

export function Problem({ problem, onRetry = null }) {
  const left = useCountdown(problem && problem.retryAfter)
  if (!problem) return null
  return (
    <div className="note error" role="alert">
      <strong>{problem.title}.</strong> {problem.text}
      {problem.retryAfter ? <> {left > 0 ? `You can try again in ${waitText(left)}.` : 'You can try again now.'}</> : null}
      {problem.retryable && onRetry && left === 0 && (
        <> <button className="link plain" onClick={onRetry}>Try again</button></>
      )}
    </div>
  )
}

// ----------------------------------------------------------------------------------------------------------------------------- documents

function DocumentForm({ onAdded, count }) {
  const [title, setTitle] = useState('')
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState(null)
  const [problem, setProblem] = useState(null)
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
    setProblem(null)
    try {
      const result = await addDocument(title.trim(), text)
      setMessage(result.created ? `Added “${result.title}” (${result.chunks} chunk${result.chunks === 1 ? '' : 's'}).` : 'That document was already ingested; nothing changed.')
      if (result.created) {
        setTitle('')
        setText('')
      }
      onAdded()
    } catch (error) {
      setProblem(describeError(error))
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
          maxLength={MAX_TEXT}
          placeholder={'One statement per paragraph, naming the entity:\n\nThe deployment region of Orion Gateway is eu-central.'}
          required
        />
        <span className="muted small hint">{text.length.toLocaleString()} / {MAX_TEXT.toLocaleString()} characters</span>
      </label>
      <button type="submit" disabled={busy || !title.trim() || !text.trim()}>
        {busy ? 'Adding…' : 'Add document'}
      </button>
      {message && <p className="note ok" role="status">{message}</p>}
      <Problem problem={problem} />
    </form>
  )
}

function DocumentList({ documents, onDelete }) {
  if (!documents) return <p className="muted skeleton">Loading your documents…</p>
  if (documents.length === 0) return <p className="empty">No documents yet. Add one above to start asking questions.</p>
  return (
    <ul className="docs">
      {documents.map((doc) => (
        <li key={doc.doc_id}>
          <div>
            <strong>{doc.title}</strong>
            <div className="muted small">
              {doc.chunks} chunk{doc.chunks === 1 ? '' : 's'} · {doc.source} · {doc.visible_date}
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

export function RemoveDocumentDialog({ doc, onCancel, onConfirm, busy, problem }) {
  const [purge, setPurge] = useState(false)
  return (
    <Dialog title="Remove this document?" onClose={busy ? () => {} : onCancel}>
      <p>
        “<strong>{doc.title}</strong>” and its text will be deleted from your workspace now.
      </p>
      <p className="muted small">
        Answers you already received keep a stored copy of the passages they quoted, for {RETENTION_DAYS} days (they are then deleted automatically). Tick the box to delete those answers as well.
      </p>
      <label className="check">
        <input type="checkbox" checked={purge} onChange={(e) => setPurge(e.target.checked)} disabled={busy} />
        Also delete the saved answers that used this document
      </label>
      <Problem problem={problem} />
      <div className="row end">
        <button className="secondary" onClick={onCancel} disabled={busy}>
          Cancel
        </button>
        <button className="danger" onClick={() => onConfirm(purge)} disabled={busy}>
          {busy ? 'Removing…' : purge ? 'Remove document and answers' : 'Remove document'}
        </button>
      </div>
    </Dialog>
  )
}

// ----------------------------------------------------------------------------------------------------------------------------- asking

function Ask({ disabled, status, onAsked, onQueue, shown, corpusVersion, documents }) {
  const [question, setQuestion] = useState('')
  const [policy, setPolicy] = useState(POLICIES[0].id)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState(null)
  const queue = queueLine(status && status.queue)

  // While a question is in flight, watch the queue so the user sees what they are waiting for.
  useEffect(() => {
    if (!busy) return undefined
    const timer = setInterval(() => getStatus().then(onQueue).catch(() => {}), 3000)
    return () => clearInterval(timer)
  }, [busy, onQueue])

  async function submit(event) {
    if (event) event.preventDefault()
    if (!question.trim() || busy) return
    setBusy(true)
    setProblem(null)
    const started = performance.now()
    try {
      const response = await ask(question.trim(), policy)
      onAsked(response, Math.round(performance.now() - started))
    } catch (error) {
      const described = describeError(error)
      if (!described.sessionEnded) setProblem(described) // a ended session is handled by the app: it returns to the sign-in screen
    } finally {
      setBusy(false)
    }
  }

  return (
    <>
      <form onSubmit={submit} className="stack">
        <label>
          Question
          <input value={question} onChange={(e) => setQuestion(e.target.value)} placeholder="e.g. What is the deployment region of Orion Gateway?" maxLength={1000} required />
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
        <div className="row">
          <button type="submit" disabled={busy || Boolean(disabled) || !question.trim()}>
            {busy ? 'Asking the model…' : 'Ask'}
          </button>
          {queue && (
            <span className={`queue ${queue.busy ? 'busy-queue' : ''}`} role="status" data-testid="queue">
              <span className={`dot ${queue.busy ? 'warn' : 'on'}`} /> {queue.text}
            </span>
          )}
        </div>
        {disabled && <p className="note warn">{disabled}</p>}
      </form>
      {busy && (
        <p className="muted busy" role="status">
          Waiting for the model, then retrieving and reading chunks. Questions are answered one at a time, in order; a question can take a minute or more, and the first after a
          quiet period can take longer while the model loads.
        </p>
      )}
      <Problem problem={problem} onRetry={() => submit(null)} />
      {shown && !busy && <Result result={shown.result} roundTripMs={shown.roundTrip} currentCorpus={corpusVersion} documents={documents} />}
    </>
  )
}

// ----------------------------------------------------------------------------------------------------------------------------- history

export function HistoryRow({ item, active, onOpen, onDelete, now }) {
  const [confirming, setConfirming] = useState(false)
  const answered = item.response_type === 'answer'
  const info = !answered && item.abstention_category ? CATEGORY[item.abstention_category] : null
  const left = daysLeft(item.created_at, now)
  return (
    <li className={active ? 'active' : ''}>
      <div className="grow">
        <button className="link plain left" onClick={() => onOpen(item)} aria-label={`Open the answer to: ${item.question}`}>
          {item.question}
        </button>
        <div className="muted small">
          <span className={`badge ${answered ? 'good' : info ? info.tone : 'neutral'}`}>{answered ? 'Answer' : info ? info.title : 'Abstained'}</span> {ago(item.created_at, now)} · kept {left} more day{left === 1 ? '' : 's'}
        </div>
      </div>
      {confirming ? (
        <span className="row">
          <button className="link" onClick={() => onDelete(item)}>Delete</button>
          <button className="link plain" onClick={() => setConfirming(false)}>Keep</button>
        </span>
      ) : (
        <button className="link" onClick={() => setConfirming(true)} aria-label={`Delete the answer to: ${item.question}`}>
          Delete
        </button>
      )}
    </li>
  )
}

export function History({ items, error, activeId, onOpen, onDelete, onClear, now }) {
  return (
    <section className="card" aria-label="History">
      <div className="row between">
        <h2>History</h2>
        {items && items.length > 0 && (
          <button className="link" onClick={onClear}>
            Clear history
          </button>
        )}
      </div>
      <p className="muted small" data-testid="retention">
        Your questions and answers are kept for {RETENTION_DAYS} days and then deleted automatically. Only you can see them. You can delete any answer, or clear everything, at any time.
      </p>
      {error && <p className="note error">{error}</p>}
      {!items && !error && <p className="muted skeleton">Loading your history…</p>}
      {items && items.length === 0 && <p className="empty">No questions yet. Your answers will appear here.</p>}
      {items && items.length > 0 && (
        <ul className="history">
          {items.map((item) => (
            <HistoryRow key={item.query_id} item={item} active={item.query_id === activeId} onOpen={onOpen} onDelete={onDelete} now={now} />
          ))}
        </ul>
      )}
    </section>
  )
}

// ----------------------------------------------------------------------------------------------------------------------------- the signed-in page

export default function Workspace({ user, onLogout }) {
  const [status, setStatus] = useState(null)
  const [statusError, setStatusError] = useState(false)
  const [documents, setDocuments] = useState(null)
  const [listError, setListError] = useState(null)
  const [history, setHistory] = useState(null)
  const [historyError, setHistoryError] = useState(null)
  const [shown, setShown] = useState(null)
  const [removing, setRemoving] = useState(null)
  const [removeBusy, setRemoveBusy] = useState(false)
  const [removeProblem, setRemoveProblem] = useState(null)
  const [clearing, setClearing] = useState(false)
  const [notice, setNotice] = useState(null)
  const now = new Date()

  const refresh = useCallback(async () => {
    const [s, d, h] = await Promise.allSettled([getStatus(), listDocuments(), listQueries(100)])
    if (s.status === 'fulfilled') {
      setStatus(s.value)
      setStatusError(false)
    } else setStatusError(true)
    if (d.status === 'fulfilled') {
      setDocuments(d.value.documents)
      setListError(null)
    } else setListError(describeError(d.reason).text)
    if (h.status === 'fulfilled') {
      setHistory(h.value.queries)
      setHistoryError(null)
    } else setHistoryError(describeError(h.reason).text)
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  async function confirmRemove(purge) {
    setRemoveBusy(true)
    setRemoveProblem(null)
    try {
      await deleteDocument(removing.doc_id, purge)
      setNotice(`Removed “${removing.title}”${purge ? ' and the answers that used it' : ''}.`)
      setRemoving(null)
      if (purge) setShown((current) => (current && current.result.citations.some((c) => c.doc_id === removing.doc_id) ? null : current))
      await refresh()
    } catch (error) {
      const described = describeError(error)
      if (!described.sessionEnded) setRemoveProblem(described)
    } finally {
      setRemoveBusy(false)
    }
  }

  async function open(item) {
    try {
      const record = await getQuery(item.query_id)
      setShown({ result: record, roundTrip: record.usage ? record.usage.wall_ms : 0, fromHistory: true })
      window.scrollTo({ top: 0, behavior: 'smooth' })
    } catch (error) {
      const described = describeError(error)
      if (!described.sessionEnded) setHistoryError(described.text)
      refresh()
    }
  }

  async function removeAnswer(item) {
    try {
      await deleteQuery(item.query_id)
      setNotice('Answer deleted.')
      if (shown && shown.result.query_id === item.query_id) setShown(null)
    } catch (error) {
      const described = describeError(error)
      if (!described.sessionEnded) setHistoryError(described.text)
    }
    refresh()
  }

  async function clearAll() {
    try {
      const result = await clearQueries()
      setNotice(`History cleared (${result.deleted} answer${result.deleted === 1 ? '' : 's'} deleted).`)
      setShown(null)
      setClearing(false)
    } catch (error) {
      const described = describeError(error)
      if (!described.sessionEnded) setHistoryError(described.text)
      setClearing(false)
    }
    refresh()
  }

  const blocked = statusError
    ? 'The API is not reachable.'
    : status && !status.provider_enabled
      ? 'No language model is configured on the server, so questions cannot be answered yet.'
      : status && status.documents === 0
        ? 'Add a document first.'
        : null

  return (
    <div className="page">
      <Header health={status} error={statusError} user={user} onLogout={onLogout} />
      {listError && <p className="note error" role="alert">{listError}</p>}
      {notice && (
        <p className="note ok dismissible" role="status">
          {notice} <button className="link plain" onClick={() => setNotice(null)} aria-label="Dismiss">Dismiss</button>
        </p>
      )}
      <main className="grid">
        <section className="card" aria-label="Documents">
          <h2>Documents</h2>
          <DocumentForm onAdded={refresh} count={documents ? documents.length : 0} />
          <h3>Ingested</h3>
          <DocumentList documents={documents} onDelete={(doc) => { setRemoveProblem(null); setRemoving(doc) }} />
        </section>
        <section className="card" aria-label="Ask a question">
          <h2>Ask a question</h2>
          <p className="muted small">Answers are looked up as facts: the question must name an entity and one of the known attributes (region, tier, owner team, …).</p>
          <Ask
            disabled={blocked}
            status={status}
            onQueue={setStatus}
            onAsked={(result, roundTrip) => { setShown({ result, roundTrip, fromHistory: false }); refresh() }}
            shown={shown}
            corpusVersion={status ? status.corpus_version : null}
            documents={documents}
          />
        </section>
      </main>
      <History
        items={history}
        error={historyError}
        activeId={shown ? shown.result.query_id : null}
        onOpen={open}
        onDelete={removeAnswer}
        onClear={() => setClearing(true)}
        now={now}
      />
      {removing && <RemoveDocumentDialog doc={removing} busy={removeBusy} problem={removeProblem} onCancel={() => setRemoving(null)} onConfirm={confirmRemove} />}
      {clearing && (
        <Dialog title="Clear your whole history?" onClose={() => setClearing(false)}>
          <p>Every saved question and answer in your workspace will be deleted now. Your documents are not affected.</p>
          <div className="row end">
            <button className="secondary" onClick={() => setClearing(false)}>Cancel</button>
            <button className="danger" onClick={clearAll}>Delete all answers</button>
          </div>
        </Dialog>
      )}
      <footer className="muted small">
        Private to your account · answers come from the documents in your workspace only · the model runs on the operator's own server · every answer is stored with its corpus version and evidence for {RETENTION_DAYS} days.
      </footer>
    </div>
  )
}
