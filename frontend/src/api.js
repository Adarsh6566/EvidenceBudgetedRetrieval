// Thin client for the EvidenceBudgetedRetrieval API. All calls go through the same-origin /api proxy (see vite.config.js and deploy/nginx.conf), so the browser
// attaches the session cookie and the Origin header itself; this code never sees, stores or sends a token or a password except in the request body of a sign-in form.

export class ApiError extends Error {
  constructor(status, code, message, retryAfter = null) {
    super(message)
    this.status = status
    this.code = code
    this.retryAfter = retryAfter // seconds, from the Retry-After header of an overload or rate-limit answer
  }
}

// Called when the server says the session is gone (401 not_authenticated) on any call except the sign-in forms themselves.
let onUnauthorized = null
export function setUnauthorizedHandler(handler) {
  onUnauthorized = handler
}

function describe(detail, status) {
  if (detail && typeof detail === 'object' && !Array.isArray(detail) && detail.message) return [detail.code || `http_${status}`, detail.message]
  if (Array.isArray(detail)) return ['invalid_request', detail.map((d) => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; ')]
  if (typeof detail === 'string') return [`http_${status}`, detail]
  return [`http_${status}`, `The server answered HTTP ${status}.`]
}

async function request(method, path, body, { quiet = false } = {}) {
  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      credentials: 'same-origin',
    })
  } catch {
    throw new ApiError(0, 'unreachable', 'Cannot reach the API. Is the backend running?')
  }
  let data = null
  try {
    data = await response.json()
  } catch {
    /* non-JSON body */
  }
  if (!response.ok) {
    const [code, message] = describe(data && data.detail, response.status)
    const header = response.headers && typeof response.headers.get === 'function' ? Number(response.headers.get('Retry-After')) : NaN
    const error = new ApiError(response.status, code, message, Number.isFinite(header) && header > 0 ? header : null)
    if (response.status === 401 && code === 'not_authenticated' && onUnauthorized && !quiet) onUnauthorized(error)
    throw error
  }
  return data
}

export const getHealth = () => request('GET', '/health')
export const getStatus = () => request('GET', '/status')
// Asked at start-up and when signing out: a 401 there is the normal answer for a visitor who is not signed in, not an ended session.
export const getMe = () => request('GET', '/auth/me', undefined, { quiet: true })
export const login = (email, password) => request('POST', '/auth/login', { email, password })
export const logout = () => request('POST', '/auth/logout', undefined, { quiet: true })
export const acceptInvite = (token, password, displayName) => request('POST', '/auth/accept-invite', { token, password, display_name: displayName || '' })
export const acceptReset = (token, password) => request('POST', '/auth/accept-reset', { token, password })
export const changePassword = (currentPassword, newPassword) => request('POST', '/auth/password', { current_password: currentPassword, new_password: newPassword })

export const listDocuments = () => request('GET', '/documents')
export const addDocument = (title, text) => request('POST', '/documents', { title, text })
export const deleteDocument = (docId, purgeHistory = false) => request('DELETE', `/documents/${encodeURIComponent(docId)}${purgeHistory ? '?purge_history=true' : ''}`)

export const ask = (question, policy) => request('POST', '/query', { question, policy })
export const listQueries = (limit = 50, before = null) => request('GET', `/queries?limit=${limit}${before ? `&before=${before}` : ''}`)
export const getQuery = (id) => request('GET', `/queries/${encodeURIComponent(id)}`)
export const deleteQuery = (id) => request('DELETE', `/queries/${encodeURIComponent(id)}`)
export const clearQueries = () => request('DELETE', '/queries')
