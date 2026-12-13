export type User = { id: string; email: string; display_name: string; role: string }
export type KnowledgeBase = { id: string; name: string; description: string; role: 'owner' | 'editor' | 'viewer' }
export type DocumentRow = { id: string; filename: string; status: string; visibility: string; version: number; chunk_count: number; created_at: string }
export type Citation = { source_id: string; document_id: string; filename: string; page?: number | null; section?: string | null; row?: number | null; chunk_id: string; snippet: string; viewer_url: string; dense_score?: number }
export type ChatMessage = { id: string; role: 'user' | 'assistant'; content: string; latency_ms?: number | null; citations: Citation[] }
export type Job = { id: string; kb_id: string; document_id: string; filename: string; state: string; progress: number; error?: string | null }

const API = '/api/v1'

function readCookie(name: string) {
  return document.cookie.split('; ').find((part) => part.startsWith(`${name}=`))?.split('=').slice(1).join('=')
}

export class ApiError extends Error {
  status: number
  code?: string

  constructor(message: string, status: number, code?: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export async function api<T>(path: string, options: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  const method = options.method ?? 'GET'
  const headers: Record<string, string> = {}
  let body: BodyInit | undefined
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method)) {
    await fetch(`${API}/auth/csrf`, { credentials: 'include', cache: 'no-store' })
    const csrf = readCookie('nexusrag_csrf')
    if (csrf) headers['X-CSRF-Token'] = decodeURIComponent(csrf)
  }
  if (options.form) body = options.form
  else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json'
    body = JSON.stringify(options.body)
  }
  const response = await fetch(`${API}${path}`, { method, headers, body, credentials: 'include', cache: 'no-store' })
  if (response.status === 204) return undefined as T
  const result = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = result?.detail
    throw new ApiError(detail?.message ?? 'The request could not be completed.', response.status, detail?.code)
  }
  return result as T
}

export const locationLabel = (item: Pick<Citation, 'page' | 'section' | 'row'>) => {
  if (item.page) return `Page ${item.page}`
  if (item.row) return `Row ${item.row}`
  return item.section ?? 'Source passage'
}
