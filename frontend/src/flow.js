// Pure helpers of the user journey (no React, no network): links, error wording, waiting times and dates. Tested without a browser.

export const RETENTION_DAYS = 30
const TOKEN = /^[A-Za-z0-9_-]{20,200}$/

// An invitation or reset link carries its one-time token in the URL FRAGMENT (#invite=... / #reset=...), which the browser never sends to a server or in a Referer header.
export function parseFragment(hash) {
  const match = /^#(invite|reset)=([^&]*)$/.exec(hash || '')
  if (!match) return null
  const token = decodeURIComponent(match[2])
  return TOKEN.test(token) ? { kind: match[1], token } : { kind: match[1], token: null } // a malformed token is still recognised as a link, so the page can say it is broken
}

// Removes the fragment from the address bar and the history entry, so the token does not linger after it has been used (or found broken).
export function clearFragment(win = window) {
  if (win.location.hash) win.history.replaceState(null, '', win.location.pathname + win.location.search)
}

const RETRYABLE = new Set(['model_busy', 'model_busy_timeout', 'workspace_busy', 'rate_limited', 'query_in_progress'])

export function waitText(seconds) {
  if (!seconds || seconds < 1) return 'a moment'
  if (seconds < 90) return `${Math.round(seconds)} second${Math.round(seconds) === 1 ? '' : 's'}`
  return `${Math.round(seconds / 60)} minutes`
}

// What the user is told, whatever went wrong. {title, text, retryAfter, retryable, sessionEnded}
export function describeError(error) {
  const code = error && error.code
  const wait = error && error.retryAfter
  switch (code) {
    case 'model_busy':
      return { title: 'The model is busy', text: `Other questions are waiting for the model, so yours was not started. Try again in ${waitText(wait)}.`, retryAfter: wait || 30, retryable: true }
    case 'model_busy_timeout':
      return { title: 'The model stayed busy', text: `Your question waited its turn but the model did not become free in time. Nothing was lost; try again in ${waitText(wait)}.`, retryAfter: wait || 30, retryable: true }
    case 'query_in_progress':
      return { title: 'A question of yours is already running', text: 'Wait for its answer before asking the next one.', retryAfter: wait || 10, retryable: true }
    case 'workspace_busy':
      return { title: 'Still working on your last change', text: 'Your previous upload or removal is still being processed. Try again in a moment.', retryAfter: wait || 2, retryable: true }
    case 'rate_limited':
      return { title: 'Too many attempts', text: `Please wait ${waitText(wait)} and try again.`, retryAfter: wait || 60, retryable: true }
    case 'not_authenticated':
      return { title: 'Your session has ended', text: 'Please sign in again.', retryAfter: null, retryable: false, sessionEnded: true }
    case 'invalid_credentials':
      return { title: 'Could not sign in', text: error.message, retryAfter: null, retryable: false }
    case 'invalid_invite':
      return { title: 'This link does not work', text: error.message + ' Ask the administrator for a new one.', retryAfter: null, retryable: false }
    case 'origin_required':
    case 'origin_not_allowed':
      return { title: 'Request blocked', text: 'The server refused this request because it did not come from this site. Reload the page and try again.', retryAfter: null, retryable: false }
    case 'provider_disabled':
      return { title: 'No language model', text: 'The server has no language model configured, so questions cannot be answered.', retryAfter: null, retryable: false }
    case 'empty_corpus':
      return { title: 'Nothing to search yet', text: 'Add a document first.', retryAfter: null, retryable: false }
    case 'unreachable':
      return { title: 'Cannot reach the server', text: error.message, retryAfter: 5, retryable: true }
    default:
      return { title: 'Something went wrong', text: (error && error.message) || 'Unknown error.', retryAfter: null, retryable: RETRYABLE.has(code) }
  }
}

// "just now", "5 min ago", "3 h ago", "2 days ago", else the date. `now` is a Date (injectable for tests).
export function ago(iso, now = new Date()) {
  const then = new Date(iso)
  if (Number.isNaN(then.getTime())) return ''
  const seconds = Math.max(0, Math.round((now - then) / 1000))
  if (seconds < 60) return 'just now'
  if (seconds < 3600) return `${Math.floor(seconds / 60)} min ago`
  if (seconds < 86400) return `${Math.floor(seconds / 3600)} h ago`
  if (seconds < 7 * 86400) return `${Math.floor(seconds / 86400)} day${Math.floor(seconds / 86400) === 1 ? '' : 's'} ago`
  return then.toISOString().slice(0, 10)
}

// Whole days until a stored answer is deleted automatically (never negative).
export function daysLeft(iso, now = new Date(), retention = RETENTION_DAYS) {
  const then = new Date(iso)
  if (Number.isNaN(then.getTime())) return retention
  return Math.max(0, Math.ceil(retention - (now - then) / 86400000))
}

export function queueLine(queue) {
  if (!queue) return null
  if (!queue.running && !queue.waiting) return { busy: false, text: 'The model is free.' }
  const waiting = queue.waiting || 0
  return { busy: true, text: waiting ? `The model is busy · ${waiting} question${waiting === 1 ? '' : 's'} waiting` : 'The model is busy with one question.' }
}
