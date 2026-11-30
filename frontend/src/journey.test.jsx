// The authenticated journey: links, error wording, session handling, history and the screens. Vitest without a DOM: components are rendered to static markup and the
// network is stubbed, so these run anywhere. (The real browser journey is checked by deploy/smoke_accounts.py against a running stack.)
import { renderToStaticMarkup } from 'react-dom/server'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Header } from './App.jsx'
import { acceptInvite, clearQueries, deleteDocument, deleteQuery, getMe, listQueries, login, setUnauthorizedHandler, ApiError } from './api.js'
import { BrokenLink, InviteScreen, LoginScreen, ResetScreen } from './auth.jsx'
import { ago, clearFragment, daysLeft, describeError, parseFragment, queueLine, RETENTION_DAYS, waitText } from './flow.js'
import { History, HistoryRow, RemoveDocumentDialog } from './workspace.jsx'

const TOKEN = 'abcdefghijklmnopqrstuvwxyz0123456789_-ABCDEFG'

describe('links', () => {
  it('reads an invitation or reset token from the URL fragment', () => {
    expect(parseFragment(`#invite=${TOKEN}`)).toEqual({ kind: 'invite', token: TOKEN })
    expect(parseFragment(`#reset=${TOKEN}`)).toEqual({ kind: 'reset', token: TOKEN })
  })

  it('recognises a damaged link instead of ignoring it, and ignores everything else', () => {
    expect(parseFragment('#invite=short')).toEqual({ kind: 'invite', token: null })
    expect(parseFragment(`#invite=${TOKEN}&x=1`)).toBeNull()
    expect(parseFragment(`#invite=${'a b'.repeat(10)}`)).toEqual({ kind: 'invite', token: null })
    for (const other of ['', '#', '#section', '#signup=abc', null, undefined]) expect(parseFragment(other)).toBeNull()
  })

  it('removes the one-time token from the address bar once it is used, and touches nothing otherwise', () => {
    const replaceState = vi.fn()
    clearFragment({ location: { hash: `#invite=${TOKEN}`, pathname: '/app', search: '?a=1' }, history: { replaceState } })
    expect(replaceState).toHaveBeenCalledWith(null, '', '/app?a=1')
    const untouched = vi.fn()
    clearFragment({ location: { hash: '', pathname: '/', search: '' }, history: { replaceState: untouched } })
    expect(untouched).not.toHaveBeenCalled()
  })
})

describe('what the user is told', () => {
  const err = (code, message = 'server text', retryAfter = null) => Object.assign(new ApiError(400, code, message), { retryAfter })

  it('explains an overloaded model with the server wait, and a default when the header is missing', () => {
    expect(describeError(err('model_busy', 'x', 30))).toMatchObject({ title: 'The model is busy', retryAfter: 30, retryable: true })
    expect(describeError(err('model_busy', 'x', 30)).text).toContain('30 seconds')
    expect(describeError(err('model_busy')).retryAfter).toBe(30)
    expect(describeError(err('model_busy_timeout', 'x', 30))).toMatchObject({ retryable: true, retryAfter: 30 })
    expect(describeError(err('query_in_progress'))).toMatchObject({ retryable: true, retryAfter: 10 })
    expect(describeError(err('workspace_busy', 'x', 2))).toMatchObject({ retryable: true, retryAfter: 2 })
    expect(describeError(err('rate_limited', 'x', 120)).text).toContain('2 minutes')
  })

  it('keeps the server wording for sign-in failures and says what to do about a bad link', () => {
    expect(describeError(err('invalid_credentials', 'The e-mail address or password is not right.')).text).toBe('The e-mail address or password is not right.')
    expect(describeError(err('invalid_invite', 'This link is not valid.')).text).toContain('Ask the administrator for a new one')
  })

  it('treats a gone session as the end of the session, not as a failure to retry', () => {
    expect(describeError(err('not_authenticated'))).toMatchObject({ sessionEnded: true, retryable: false })
    expect(describeError(err('origin_required')).title).toBe('Request blocked')
    expect(describeError(err('unreachable', 'Cannot reach the API.'))).toMatchObject({ retryable: true })
    expect(describeError(new Error('boom')).text).toBe('boom')
    expect(describeError(null).text).toBe('Unknown error.')
  })

  it('words waits and ages plainly', () => {
    expect([waitText(0), waitText(1), waitText(30), waitText(89), waitText(300)]).toEqual(['a moment', '1 second', '30 seconds', '89 seconds', '5 minutes'])
    const now = new Date('2026-11-20T12:00:00Z')
    expect([ago('2026-11-20T11:59:50Z', now), ago('2026-11-20T11:55:00Z', now), ago('2026-11-20T09:00:00Z', now), ago('2026-11-18T12:00:00Z', now), ago('2026-10-01T00:00:00Z', now), ago('nonsense', now)])
      .toEqual(['just now', '5 min ago', '3 h ago', '2 days ago', '2026-10-01', ''])
    expect([daysLeft('2026-11-20T12:00:00Z', now), daysLeft('2026-11-10T12:00:00Z', now), daysLeft('2026-10-01T00:00:00Z', now), daysLeft('bad', now)]).toEqual([30, 20, 0, 30])
  })

  it('describes the model queue', () => {
    expect(queueLine(null)).toBeNull()
    expect(queueLine({ running: false, waiting: 0 })).toEqual({ busy: false, text: 'The model is free.' })
    expect(queueLine({ running: true, waiting: 0 }).text).toBe('The model is busy with one question.')
    expect(queueLine({ running: true, waiting: 3 }).text).toBe('The model is busy · 3 questions waiting')
    expect(queueLine({ running: true, waiting: 1 }).text).toContain('1 question waiting')
  })
})

describe('api client and the session', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    setUnauthorizedHandler(null)
  })
  const reply = (status, body, headers = {}) => vi.fn().mockResolvedValue({ ok: status < 400, status, json: async () => body, headers: { get: (name) => headers[name] ?? null } })

  it('hands the Retry-After of an overload answer to the caller', async () => {
    vi.stubGlobal('fetch', reply(503, { detail: { code: 'model_busy', message: 'busy' } }, { 'Retry-After': '30' }))
    await expect(listQueries()).rejects.toMatchObject({ status: 503, code: 'model_busy', retryAfter: 30 })
    vi.stubGlobal('fetch', reply(503, { detail: { code: 'model_busy', message: 'busy' } }, { 'Retry-After': 'soon' }))
    await expect(listQueries()).rejects.toMatchObject({ retryAfter: null })
  })

  it('tells the app when the session is gone, on any data call', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    vi.stubGlobal('fetch', reply(401, { detail: { code: 'not_authenticated', message: 'Sign in first.' } }))
    await expect(listQueries()).rejects.toMatchObject({ status: 401 })
    expect(handler).toHaveBeenCalledTimes(1)
  })

  it('does not call a missing session at start-up, or a wrong password, an ended session', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    vi.stubGlobal('fetch', reply(401, { detail: { code: 'not_authenticated', message: 'Sign in first.' } }))
    await expect(getMe()).rejects.toMatchObject({ status: 401 })
    vi.stubGlobal('fetch', reply(401, { detail: { code: 'invalid_credentials', message: 'Not right.' } }))
    await expect(login('a@example.org', 'x')).rejects.toMatchObject({ code: 'invalid_credentials' })
    expect(handler).not.toHaveBeenCalled()
  })

  it('sends credentials with the same-origin cookie and the right verbs and paths', async () => {
    const fetchMock = reply(200, { deleted: 1, user: {} })
    vi.stubGlobal('fetch', fetchMock)
    await login('a@example.org', 'pw pw pw pw pw')
    await acceptInvite('tok', 'pw pw pw pw pw', 'Ann')
    await deleteDocument('d_1')
    await deleteDocument('d_1', true)
    await deleteQuery(5)
    await clearQueries()
    await listQueries(20, 9)
    const calls = fetchMock.mock.calls.map(([url, init]) => [init.method || 'GET', url, init.credentials])
    expect(calls).toEqual([
      ['POST', '/api/auth/login', 'same-origin'], ['POST', '/api/auth/accept-invite', 'same-origin'], ['DELETE', '/api/documents/d_1', 'same-origin'],
      ['DELETE', '/api/documents/d_1?purge_history=true', 'same-origin'], ['DELETE', '/api/queries/5', 'same-origin'], ['DELETE', '/api/queries', 'same-origin'],
      ['GET', '/api/queries?limit=20&before=9', 'same-origin'],
    ])
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({ token: 'tok', password: 'pw pw pw pw pw', display_name: 'Ann' })
    for (const [, init] of fetchMock.mock.calls) expect(Object.keys(init.headers || {}).map((k) => k.toLowerCase())).not.toContain('authorization') // no token ever travels in a script-set header
  })
})

describe('screens', () => {
  const html = (node) => renderToStaticMarkup(node)

  it('sign-in asks for e-mail and password with the right autocomplete hints, shows a notice, and offers no sign-up', () => {
    const out = html(<LoginScreen onSignedIn={() => {}} notice="Your session has ended. Please sign in again." />)
    expect(out).toContain('type="email"')
    expect(out).toContain('autoComplete="username"')
    expect(out).toContain('autoComplete="current-password"')
    expect(out).toContain('Your session has ended')
    expect(out).toContain('invitation only')
    expect(out).not.toMatch(/sign up|register/i)
  })

  it('the invitation screen asks for a new password twice, never shows the token, and the broken-link screen explains itself', () => {
    const out = html(<InviteScreen token={TOKEN} onDone={() => {}} onCancel={() => {}} />)
    expect(out).toContain('set up your account')
    expect(out.match(/autoComplete="new-password"/g)).toHaveLength(2)
    expect(out).toContain('At least 12 characters')
    expect(out).not.toContain(TOKEN)
    const broken = html(<InviteScreen token={null} onDone={() => {}} onCancel={() => {}} />)
    expect(broken).toContain('This link is not valid')
    expect(html(<ResetScreen token={null} onCancel={() => {}} />)).toContain('This link is not valid')
    expect(html(<BrokenLink onCancel={() => {}} />)).toContain('Go to sign in')
    expect(html(<ResetScreen token={TOKEN} onCancel={() => {}} />)).toContain('Choose a new password')
  })

  it('the header shows who is signed in with a way out, or says the server is in local mode', () => {
    const health = { status: 'ok', api_version: '0.3.0', documents: 1, corpus_version: 'abc', model: { model_id: 'm' } }
    const signedIn = html(<Header health={health} error={false} user={{ email: 'a@example.org', local: false }} onLogout={() => {}} />)
    expect(signedIn).toContain('a@example.org')
    expect(signedIn).toContain('Sign out')
    const local = html(<Header health={health} error={false} user={{ email: 'local@localhost', local: true }} onLogout={null} />)
    expect(local).toContain('Local mode')
    expect(local).not.toContain('Sign out')
  })
})

describe('history and deletion', () => {
  const now = new Date('2026-11-20T12:00:00Z')
  const item = (over = {}) => ({ query_id: 3, created_at: '2026-11-10T12:00:00Z', question: 'What is the region of Orion?', policy: 'budgeted', response_type: 'answer', abstention_category: null, ...over })

  it('states the 30-day retention and the right to delete, always', () => {
    for (const items of [null, [], [item()]]) {
      const out = renderToStaticMarkup(<History items={items} error={null} activeId={null} onOpen={() => {}} onDelete={() => {}} onClear={() => {}} now={now} />)
      expect(out).toContain(`kept for ${RETENTION_DAYS} days`)
      expect(out).toContain('delete any answer, or clear everything')
    }
  })

  it('has loading, empty and error states', () => {
    const render = (props) => renderToStaticMarkup(<History items={undefined} error={null} activeId={null} onOpen={() => {}} onDelete={() => {}} onClear={() => {}} now={now} {...props} />)
    expect(render({ items: null })).toContain('Loading your history')
    expect(render({ items: [] })).toContain('No questions yet')
    expect(render({ items: [], })).not.toContain('Clear history')
    expect(render({ items: null, error: 'The server answered HTTP 500.' })).toContain('HTTP 500')
  })

  it('lists each answer with its outcome, age and how long it is kept, and offers deletion of one or all', () => {
    const out = renderToStaticMarkup(
      <History items={[item(), item({ query_id: 2, response_type: 'abstain', abstention_category: 'model_failure', question: 'Second?' })]} error={null} activeId={3} onOpen={() => {}} onDelete={() => {}} onClear={() => {}} now={now} />,
    )
    expect(out).toContain('What is the region of Orion?')
    expect(out).toContain('Answer')
    expect(out).toContain('Model failure')
    expect(out).toContain('kept 20 more days')
    expect(out).toContain('Clear history')
    expect(out).toContain('class="active"')
    expect(out.match(/Delete the answer to/g)).toHaveLength(2)
  })

  it('a row about to expire says so in the singular', () => {
    const out = renderToStaticMarkup(<HistoryRow item={item({ created_at: '2026-10-22T12:00:00Z' })} active={false} onOpen={() => {}} onDelete={() => {}} now={now} />)
    expect(out).toContain('kept 1 more day<')
  })

  it('removing a document explains what happens to the saved answers and offers to delete them too', () => {
    const out = renderToStaticMarkup(<RemoveDocumentDialog doc={{ doc_id: 'd_1', title: 'Orion Gateway' }} busy={false} problem={null} onCancel={() => {}} onConfirm={() => {}} />)
    expect(out).toContain('Orion Gateway')
    expect(out).toContain('role="dialog"')
    expect(out).toContain('for 30 days')
    expect(out).toContain('Also delete the saved answers that used this document')
    expect(out).toContain('Remove document<')
    expect(out).toContain('Cancel')
  })
})
