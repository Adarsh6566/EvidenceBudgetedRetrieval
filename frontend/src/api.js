// Thin client for the EvidenceBudgetedRetrieval API. All calls go through the same-origin /api proxy (see vite.config.js).

export class ApiError extends Error {
  constructor(status, code, message) {
    super(message)
    this.status = status
    this.code = code
  }
}

function describe(detail, status) {
  if (detail && typeof detail === 'object' && !Array.isArray(detail) && detail.message) return [detail.code || `http_${status}`, detail.message]
  if (Array.isArray(detail)) return ['invalid_request', detail.map((d) => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; ')]
  if (typeof detail === 'string') return [`http_${status}`, detail]
  return [`http_${status}`, `The server answered HTTP ${status}.`]
}

async function request(method, path, body) {
  let response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError(0, 'unreachable', 'Cannot reach the API at 127.0.0.1:8731. Is the backend running?')
  }
  let data = null
  try {
    data = await response.json()
  } catch {
    /* non-JSON body */
  }
  if (!response.ok) {
    const [code, message] = describe(data && data.detail, response.status)
    throw new ApiError(response.status, code, message)
  }
  return data
}

export const getHealth = () => request('GET', '/health')
export const listDocuments = () => request('GET', '/documents')
export const addDocument = (title, text) => request('POST', '/documents', { title, text })
export const deleteDocument = (docId) => request('DELETE', `/documents/${encodeURIComponent(docId)}`)
export const ask = (question, policy) => request('POST', '/query', { question, policy })
