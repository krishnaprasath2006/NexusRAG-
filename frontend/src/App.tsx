import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from 'react'
import {
  Activity, Archive, ArrowUpRight, BookOpenText, ChevronDown, CircleHelp, Cpu, FilePlus2,
  FileSearch2, Gauge, KeyRound, LibraryBig, LogOut, MessageSquareText, Plus, Search,
  Settings2, ShieldCheck, Siren, SlidersHorizontal, Sparkles, Upload, UsersRound, X,
} from 'lucide-react'
import { api, ApiError, type ChatMessage, type Citation, type DocumentRow, type Job, type KnowledgeBase, type User } from './api'

import { PasswordRecovery } from './PasswordRecovery'
import { consumeLocalLaunch, setupCode } from './local-launch'

type View = 'overview' | 'documents' | 'chat' | 'incidents' | 'evaluation' | 'access' | 'settings'
type ChatSessionRow = { id: string; kb_id: string; title: string; updated_at: string }
type ModelState = { connected: boolean; model: string; model_available: boolean; profile: string; message?: string; hardware?: { platform: string; logical_cpu_threads: number | null; ram_total_gb: number | null; gpus: Array<{ name: string; memory_total_mb: number | null }>; gpu_detection: string; note: string } }
type SourcePreview = { filename: string; page?: number; section?: string; row?: number; source_text: string; highlight: string }
type EvalResult = { method: string; queries: number; recall_at_5: number | null; recall_at_10: number | null; mrr_at_10: number | null; latency_p50_ms: number | null; latency_p95_ms: number | null; abstention_on_labeled_missing: number | null }
type Evaluation = { id: string; dataset_size: number; methods: EvalResult[]; memory_mb?: number | null; note: string; created_at?: string }

const navItems: { id: View; label: string; icon: typeof Archive }[] = [
  { id: 'overview', label: 'Overview', icon: Archive },
  { id: 'documents', label: 'Documents', icon: LibraryBig },
  { id: 'chat', label: 'Ask the archive', icon: MessageSquareText },
  { id: 'incidents', label: 'Incident desk', icon: Siren },
  { id: 'evaluation', label: 'Evaluation', icon: Gauge },
  { id: 'access', label: 'People & access', icon: UsersRound },
  { id: 'settings', label: 'Local settings', icon: Settings2 },
]

const titles: Record<View, [string, string]> = {
  overview: ['Your evidence desk', 'A clear view of what is indexed and ready to cite.'],
  documents: ['Documents', 'Add source material and follow each indexing job.'],
  chat: ['Ask the archive', 'Answers stay close to passages you can open and verify.'],
  incidents: ['Incident desk', 'Use redacted logs with approved runbooks. Suggestions only.'],
  evaluation: ['Retrieval evaluation', 'Compare search behavior on the labeled synthetic set.'],
  access: ['People & access', 'Manage accounts and who can read each knowledge base.'],
  settings: ['Local settings', 'Inspect the local model and retrieval profile.'],
}

function messageOf(error: unknown) {
  return error instanceof Error ? error.message : 'The request could not be completed.'
}

function locationText(item: Pick<Citation, 'page' | 'section' | 'row'>) {
  if (item.page) return `Page ${item.page}`
  if (item.row && item.section?.startsWith('Table ')) return `${item.section}, row ${item.row}`
  if (item.row) return `Row ${item.row}`
  return item.section || 'Source passage'
}

function App() {
  const [auth, setAuth] = useState<'loading' | 'bootstrap' | 'login' | 'ready'>('loading')
  const [user, setUser] = useState<User | null>(null)
  const [view, setView] = useState<View>('overview')
  const [knowledgeBases, setKnowledgeBases] = useState<KnowledgeBase[]>([])
  const [kbId, setKbId] = useState('')
  const [documents, setDocuments] = useState<DocumentRow[]>([])
  const [stats, setStats] = useState({ documents: 0, chunks: 0, active_jobs: 0 })
  const [model, setModel] = useState<ModelState | null>(null)
  const [messages, setMessages] = useState<ChatMessage[]>([])
  const [chatSessions, setChatSessions] = useState<ChatSessionRow[]>([])
  const [chatId, setChatId] = useState('')
  const [incidentResult, setIncidentResult] = useState<ChatMessage | null>(null)
  const [query, setQuery] = useState('')
  const [chatMode, setChatMode] = useState('hybrid')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [preview, setPreview] = useState<SourcePreview | null>(null)
  const [previewError, setPreviewError] = useState('')
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null)
  const [runs, setRuns] = useState<Evaluation[]>([])
  const [jobs, setJobs] = useState<string[]>([])
  const [jobStatus, setJobStatus] = useState<Record<string, Job>>({})
  const [privateUpload, setPrivateUpload] = useState(false)
  // Invalidate in-flight workspace reads whenever a local mutation changes the selected KB.
  const workspaceRevision = useRef(0)
  const workspaceRequest = useRef(0)

  const selectedKb = useMemo(() => knowledgeBases.find((item) => item.id === kbId) ?? null, [knowledgeBases, kbId])
  const canEdit = selectedKb?.role === 'owner' || selectedKb?.role === 'editor'
  const isAdmin = user?.role === 'admin'

  const reloadDocuments = useCallback(async () => {
    if (!kbId) return
    const [nextDocs, nextStats] = await Promise.all([
      api<DocumentRow[]>(`/knowledge-bases/${kbId}/documents`),
      api<typeof stats>(`/knowledge-bases/${kbId}/stats`),
    ])
    setDocuments(nextDocs)
    setStats(nextStats)
  }, [kbId])

  const loadRuns = useCallback(async () => {
    if (!isAdmin) return
    try {
      const result = await api<Array<{ id: string; results: Omit<Evaluation, 'id'>; created_at: string }>>('/evaluations/runs')
      setRuns(result.map((run) => ({ id: run.id, ...run.results, created_at: run.created_at })))
    } catch { /* the evaluation screen keeps its explicit empty state */ }
  }, [isAdmin])

  const loadWorkspace = useCallback(async () => {
    const requestId = ++workspaceRequest.current
    const revision = workspaceRevision.current
    // Model discovery must not delay loading the user's knowledge bases.
    const bases = await api<KnowledgeBase[]>('/knowledge-bases')
    if (requestId !== workspaceRequest.current || revision !== workspaceRevision.current) return
    setKnowledgeBases(bases)
    setKbId((current) => current && bases.some((item) => item.id === current) ? current : bases[0]?.id ?? '')
  }, [])

  useEffect(() => {
    let active = true
    const boot = async () => {
      try {
        const launch = consumeLocalLaunch()
        if (launch) {
          try {
            const result = await launch
            if (active && !result.open_account_setup) { setUser(result.user); setAuth('ready'); setError('') }
            return
          } catch (cause) {
            if (active) { setError(messageOf(cause)); setAuth('login') }
            return
          }
        }
        await fetch('/api/v1/auth/csrf', { credentials: 'include', cache: 'no-store' })
        const status = await api<{ needs_bootstrap: boolean }>('/auth/status')
        if (status.needs_bootstrap) {
          if (active) setAuth('bootstrap')
          return
        }
        try {
          const result = await api<{ user: User }>('/auth/me')
          if (active) { setUser(result.user); setAuth('ready') }
        } catch {
          if (active) setAuth('login')
        }
      } catch (cause) {
        if (active) { setError(`The local API is not responding. Start the backend and reload. ${messageOf(cause)}`); setAuth('login') }
      }
    }
    void boot()
    return () => { active = false }
  }, [])

  useEffect(() => {
    if (auth !== 'ready') return
    void loadWorkspace().catch((cause) => setError(messageOf(cause)))
    void refreshModel()
    void loadRuns()
  }, [auth, loadWorkspace, loadRuns])

  useEffect(() => {
    if (!kbId || auth !== 'ready') {
      setDocuments([])
      setStats({ documents: 0, chunks: 0, active_jobs: 0 })
      return
    }
    void reloadDocuments().catch((cause) => setError(messageOf(cause)))
    setMessages([])
    setChatId('')
    setIncidentResult(null)
    api<ChatSessionRow[]>('/chat/sessions').then((rows) => setChatSessions(rows.filter((item) => item.kb_id === kbId))).catch(() => setChatSessions([]))
    api<Job[]>(`/knowledge-bases/${kbId}/jobs`).then((rows) => {
      setJobs(rows.map((item) => item.id))
      setJobStatus(Object.fromEntries(rows.map((item) => [item.id, item])))
    }).catch(() => { setJobs([]); setJobStatus({}) })
  }, [kbId, auth, reloadDocuments])

  useEffect(() => {
    const activeIds = jobs.filter((id) => !jobStatus[id] || ['queued', 'running'].includes(jobStatus[id].state))
    if (!activeIds.length) return
    const timer = window.setInterval(async () => {
      try {
        const results = await Promise.all(activeIds.map((id) => api<Job>(`/jobs/${id}`).catch(() => null)))
        setJobStatus((current) => ({ ...current, ...Object.fromEntries(results.filter((item): item is Job => Boolean(item)).map((item) => [item.id, item])) }))
        const failed = results.filter((item): item is Job => Boolean(item && item.state === 'failed'))
        if (failed.length) setError(failed.map((item) => `${item.filename}: ${item.error ?? 'Indexing failed.'}`).join(' '))
        if (results.some((item) => item && ['completed', 'failed'].includes(item.state))) await reloadDocuments()
      } catch { /* retain the visible job state until next poll */ }
    }, 1600)
    return () => window.clearInterval(timer)
  }, [jobs, jobStatus, reloadDocuments])

  const dismissNotice = () => { setNotice(''); setError('') }

  async function submitAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true); setError('')
    const data = new FormData(event.currentTarget)
    const body = auth === 'bootstrap'
      ? { bootstrap_token: data.get('bootstrap_token'), email: data.get('email'), password: data.get('password'), display_name: data.get('display_name') }
      : { email: data.get('email'), password: data.get('password') }
    try {
      const path = auth === 'bootstrap' ? '/auth/bootstrap' : '/auth/login'
      const result = await api<{ user: User }>(path, { method: 'POST', body })
      setUser(result.user); setAuth('ready'); setError('')
    } catch (cause) { setError(messageOf(cause)) }
    finally { setBusy(false) }
  }

  async function signOut() {
    try { await api('/auth/logout', { method: 'POST' }) }
    catch (cause) {
      if (!(cause instanceof ApiError && cause.status === 401)) {
        setError('Sign-out could not be confirmed. Check the server and try again.')
        return
      }
    }
    // Discard all private component state, including pending requests and modal content.
    window.location.replace('/')
  }

  async function createKb(name: string, description = '') {
    const created = await api<KnowledgeBase>('/knowledge-bases', { method: 'POST', body: { name, description } })
    workspaceRevision.current += 1
    setKnowledgeBases((current) => [created, ...current]); setKbId(created.id); setNotice(`“${created.name}” is ready.`)
  }

  async function uploadFiles(files: FileList | File[]) {
    if (!kbId || !canEdit) return
    setError(''); setNotice('')
    for (const file of Array.from(files)) {
      const form = new FormData(); form.set('file', file); form.set('visibility', privateUpload ? 'private' : 'kb')
      try {
        const result = await api<{ job_id?: string; status: string; filename?: string; message?: string }>(`/knowledge-bases/${kbId}/documents`, { method: 'POST', form })
        if (result.job_id) setJobs((current) => current.includes(result.job_id!) ? current : [...current, result.job_id!])
        if (result.status === 'duplicate') setNotice(result.message ?? `${file.name} is already indexed.`)
      } catch (cause) { setError(`${file.name}: ${messageOf(cause)}`) }
    }
    await reloadDocuments().catch((cause) => setError(messageOf(cause)))
  }

  async function removeDocument(document: DocumentRow) {
    if (!window.confirm(`Remove ${document.filename} and its indexed passages?`)) return
    try {
      await api(`/documents/${document.id}`, { method: 'DELETE' })
      setNotice(`${document.filename} was removed.`)
      await reloadDocuments()
    } catch (cause) { setError(messageOf(cause)) }
  }

  async function reindex(document: DocumentRow) {
    try {
      const result = await api<{ job_id: string }>(`/documents/${document.id}/reindex`, { method: 'POST' })
      setJobs((current) => current.includes(result.job_id) ? current : [...current, result.job_id]); setNotice(`Reindexing ${document.filename}.`)
    } catch (cause) { setError(messageOf(cause)) }
  }

  async function openSource(item: Citation) {
    setPreview(null); setPreviewError('')
    try {
      const queryPart = item.chunk_id ? `?chunk_id=${encodeURIComponent(item.chunk_id)}` : ''
      setPreview(await api<SourcePreview>(`/documents/${item.document_id}/source${queryPart}`))
    } catch (cause) { setPreviewError(messageOf(cause)); setPreview({ filename: item.filename, source_text: '', highlight: '' }) }
  }

  async function submitQuestion(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const text = query.trim()
    if (!text || !kbId || busy) return
    if (text.length < 2) { setError('Enter at least two characters.'); return }
    setBusy(true); setError(''); setQuery('')
    const next: ChatMessage[] = [...messages, { id: `local-${Date.now()}`, role: 'user', content: text, citations: [] }]
    setMessages(next)
    try {
      if (chatMode === 'search') {
        const hits = await api<{ results: Array<Citation & { text: string }> }>('/search', {
          method: 'POST', body: { kb_id: kbId, query: text, mode: 'hybrid', top_k: 4 },
        })
        const matches = hits.results.map(item => ({ ...item, snippet: item.text.slice(0, 480) }))
        const content = matches.length ? 'Closest source passages · search only' : 'No indexed passages available.'
        setMessages([...next, { id: 'search-' + Date.now(), role: 'assistant', content, citations: matches }])
        return
      }
      let id = chatId
      if (!id) {
        const created = await api<{ id: string }>('/chat/sessions', { method: 'POST', body: { kb_id: kbId, title: 'New conversation' } })
        id = created.id; setChatId(id)
      }
      const answer = await api<ChatMessage & { answer?: string; citations: Citation[] }>(`/chat/sessions/${id}/messages`, { method: 'POST', body: { query: text, mode: chatMode } })
      const message: ChatMessage = { id: answer.id, role: 'assistant', content: answer.content ?? answer.answer ?? '', latency_ms: answer.latency_ms, citations: answer.citations ?? [] }
      setMessages((current) => [...current, message])
      const sessions = await api<ChatSessionRow[]>('/chat/sessions')
      setChatSessions(sessions.filter((item) => item.kb_id === kbId))
    } catch (cause) {
      setError(messageOf(cause))
      setQuery(text)
      setMessages(messages)
    } finally { setBusy(false) }
  }

  async function submitIncident(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!kbId || busy) return
    const form = new FormData(event.currentTarget)
    setBusy(true); setError(''); setEvaluation(null)
    try {
      const result = await api<{ answer: string; citations: Citation[]; abstained: boolean; latency_ms: number }>('/incidents/analyze', {
        method: 'POST', body: { kb_id: kbId, description: form.get('description'), redacted_logs: form.get('logs') },
      })
      setIncidentResult({ id: 'incident', role: 'assistant', content: result.answer, citations: result.citations })
      setNotice(`Incident review complete in ${result.latency_ms} ms. No commands were run.`)
    } catch (cause) { setError(messageOf(cause)) }
    finally { setBusy(false) }
  }

  async function openChatSession(session: ChatSessionRow) {
    setChatId(session.id); setView('chat'); setError('')
    try { setMessages(await api<ChatMessage[]>(`/chat/sessions/${session.id}/messages`)) }
    catch (cause) { setError(messageOf(cause)) }
  }

  function newChat() {
    setChatId(''); setMessages([]); setError('')
  }

  async function deleteChat() {
    if (!chatId || !window.confirm('Delete this conversation and its history?')) return
    try {
      await api(`/chat/sessions/${chatId}`, { method: 'DELETE' })
      setChatSessions((rows) => rows.filter((row) => row.id !== chatId))
      newChat()
    } catch (cause) { setError(messageOf(cause)) }
  }

  async function runEvaluation() {
    if (!kbId || busy) return
    setBusy(true); setError(''); setEvaluation(null)
    try {
      const result = await api<Evaluation>('/evaluations/run', { method: 'POST', body: { kb_id: kbId } })
      setEvaluation(result); setRuns((current) => [result, ...current])
    } catch (cause) { setError(messageOf(cause)) }
    finally { setBusy(false) }
  }

  async function refreshModel() {
    try { setModel(await api<ModelState>('/models/status')) }
    catch (cause) { setError(messageOf(cause)) }
  }

  if (auth === 'loading') return <div className="boot-screen"><span className="brand-glyph">N</span><p>Connecting to your local archive</p></div>
  if (auth === 'login' || auth === 'bootstrap') {
    return <AuthScreen mode={auth} error={error} busy={busy} onSubmit={submitAuth} />
  }

  const [title, subtitle] = titles[view]
  const lastCitations = [...messages].reverse().find((item) => item.role === 'assistant')?.citations ?? []

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand-lockup"><span className="brand-glyph">N</span><div><strong>NexusRAG</strong><small>Edge archive</small></div></div>
        <div className="workspace-stamp"><span className="live-pip" /> PRIVATE WORKSPACE</div>
        <nav className="primary-nav" aria-label="Main navigation">
          {navItems.map(({ id, label, icon: Icon }) => (
            <button className={`nav-item ${view === id ? 'active' : ''}`} key={id} onClick={() => { setView(id); setError('') }}>
              <Icon size={18} strokeWidth={1.8} /><span>{label}</span>{id === 'documents' && stats.active_jobs > 0 && <b className="nav-count">{stats.active_jobs}</b>}
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="privacy-card"><ShieldCheck size={18} /><div><strong>Stays on this device</strong><span>Search and inference use localhost.</span></div></div>
          {user?.role === 'admin' && <a className="button button-secondary button-wide guest-entry owner-action" href="/?account=1" aria-label="Change owner account"><KeyRound size={16}/><span>Change owner account</span></a>}
          <button aria-label="Sign out" className="profile-row" onClick={signOut} title="Sign out">
            <span className="avatar">{user?.display_name?.slice(0, 1).toUpperCase() ?? 'U'}</span>
            <span className="profile-copy"><strong>{user?.display_name}</strong><small>{user?.role === 'admin' ? 'Install owner' : user?.email}</small></span>
            <LogOut size={16} />
          </button>
        </div>
      </aside>

      <div className="app-main">
        <header className="topbar">
          <div className="mobile-brand"><span className="brand-glyph">N</span><strong>NexusRAG</strong></div>
          <div className="breadcrumbs"><span>Workspace</span><span className="crumb-separator">/</span><strong>{title}</strong></div>
          <div className="topbar-tools">
            {knowledgeBases.length > 0 && <label className="kb-picker"><BookOpenText size={15} /><select disabled={busy} aria-label="Knowledge base" value={kbId} onChange={(event) => setKbId(event.target.value)}>{knowledgeBases.map((kb) => <option key={kb.id} value={kb.id}>{kb.name}</option>)}</select><ChevronDown size={13} /></label>}
            <div className={`local-status ${model?.connected && model.model_available ? 'good' : 'quiet'}`} title={model?.connected ? `${model.model} on localhost${model.model_available ? '' : ' (model tag unavailable)'}` : 'Local model is not connected'}><span className="status-dot" />{model?.connected && model.model_available ? 'Local' : 'Model offline'}</div>
          </div>
        </header>

        <main className="content-area">
          <div className="page-heading"><div><h1>{title}</h1><p>{subtitle}</p></div>
            {view === 'documents' && canEdit && <button className="button button-primary" onClick={() => document.getElementById('document-input')?.click()}><Upload size={16} /> Add documents</button>}
            {view === 'chat' && chatId && <button className="button button-secondary" disabled={busy} onClick={deleteChat}>Delete conversation</button>}
          </div>
          {(error || notice) && <div className={`notice ${error ? 'notice-error' : ''}`} role={error ? 'alert' : 'status'}><span>{error || notice}</span><button onClick={dismissNotice} aria-label="Dismiss"><X size={16} /></button></div>}

          {!kbId ? <EmptyKnowledgeBases isAdmin={!!isAdmin} onCreate={createKb} /> : <>
            {view === 'overview' && <Overview kb={selectedKb} stats={stats} model={model} documents={documents} onView={setView} onAsk={(text) => { setQuery(text); setView('chat') }} onCreate={createKb} />}
            {view === 'documents' && <DocumentsView documents={documents} jobs={jobs.map((id) => jobStatus[id]).filter((item): item is Job => Boolean(item && item.kb_id === kbId))} canEdit={!!canEdit} privateUpload={privateUpload} setPrivateUpload={setPrivateUpload} onFiles={uploadFiles} onDelete={removeDocument} onReindex={reindex} onSource={openSource} />}
            {view === 'chat' && <ChatView messages={messages} sessions={chatSessions} currentSessionId={chatId} onSelectSession={openChatSession} onNewChat={newChat} query={query} setQuery={setQuery} mode={chatMode} setMode={setChatMode} busy={busy} citations={lastCitations} onSubmit={submitQuestion} onSource={openSource} onAsk={(text) => setQuery(text)} />}
            {view === 'incidents' && <IncidentView answer={incidentResult} busy={busy} onSubmit={submitIncident} onSource={openSource} />}
            {view === 'evaluation' && <EvaluationView isAdmin={!!isAdmin} current={evaluation} runs={runs} busy={busy} onRun={runEvaluation} />}
            {view === 'access' && <AccessView user={user!} kb={selectedKb!} isAdmin={!!isAdmin} />}
            {view === 'settings' && <><SettingsView model={model} kb={selectedKb!} stats={stats} onRefresh={refreshModel} /><KnowledgeBaseActions kb={selectedKb!} onChanged={loadWorkspace} /></>}
          </>}
        </main>
      </div>

      {preview && <SourceModal preview={preview} error={previewError} onClose={() => { setPreview(null); setPreviewError('') }} />}
    </div>
  )
}

function AuthScreen({ mode, error, busy, onSubmit }: { mode: 'login' | 'bootstrap'; error: string; busy: boolean; onSubmit: (event: FormEvent<HTMLFormElement>) => void }) {
  const [showPassword, setShowPassword] = useState(false)
  const [recovering, setRecovering] = useState(false)
  const showRecovery = mode === 'login' && recovering
  return <div className="auth-screen"><div className="auth-story"><div className="brand-lockup"><span className="brand-glyph">N</span><div><strong>NexusRAG</strong><small>Edge archive</small></div></div><div className="auth-art" aria-hidden="true"><div className="orbit orbit-one" /><div className="orbit orbit-two" /><div className="signal-core"><span /><span /><span /><span /></div><div className="art-tag art-tag-a">source / 04</div><div className="art-tag art-tag-b">local only</div></div><div className="auth-story-copy"><h1>Knowledge with a clear source.</h1><p>A private archive for the pages, policies, and runbooks your team already trusts.</p></div><div className="auth-footer">Your documents and questions stay on this machine.</div></div>
    <section className="auth-panel"><div className="auth-form-wrap"><span className="auth-mark"><KeyRound size={18} /></span><h2>{showRecovery ? 'Reset your password' : mode === 'bootstrap' ? 'Create your workspace' : 'Welcome back'}</h2><p>{showRecovery ? 'Verify your registered email with a one-time code.' : mode === 'bootstrap' ? setupCode ? 'Create the owner account for this computer.' : 'Open the desktop launcher to pair this browser, or enter your local setup code.' : 'Sign in to your private knowledge workspace.'}</p>
      {showRecovery ? <PasswordRecovery onBack={() => setRecovering(false)} /> : <form className="form-stack" onSubmit={onSubmit}>
        {mode === 'bootstrap' && setupCode && <input type="hidden" name="bootstrap_token" value={setupCode} />}
        {mode === 'bootstrap' && !setupCode && <>
          <Field label="One-time setup code"><input name="bootstrap_token" type="text" autoComplete="off" autoCapitalize="characters" spellCheck={false} required minLength={12} maxLength={200} placeholder="XXXXXX-XXXXXX" aria-describedby="setup-help" /></Field>
          <div className="setup-help" id="setup-help">
            <span>Find your code: open PowerShell in the project folder and run</span>
            <code>.\scripts\show-setup-code.ps1</code>
            <button type="button" className="setup-copy" onClick={() => { void navigator.clipboard?.writeText('.\\scripts\\show-setup-code.ps1') }}>Copy command</button>
          </div>
        </>}
        {mode === 'bootstrap' && <Field label="Your name"><input name="display_name" required maxLength={120} placeholder="Name shown to your team" /></Field>}
        <Field label="Email"><input name="email" type="email" autoComplete="username" required placeholder="you@company.com" /></Field>
        <Field label="Password"><input name="password" type={showPassword ? 'text' : 'password'} autoComplete={mode === 'bootstrap' ? 'new-password' : 'current-password'} minLength={mode === 'bootstrap' ? 6 : 1} maxLength={200} required placeholder={mode === 'bootstrap' ? 'At least 6 characters' : 'Your password'} /></Field>
        <label className="password-toggle"><input type="checkbox" checked={showPassword} onChange={(event) => setShowPassword(event.target.checked)} /> Show password</label>
        {mode === 'bootstrap' && <p className="password-guidance">Use 6+ characters. A longer, unique password is safer; it stays hashed on this computer.</p>}
        {error && <p className="form-error" role="alert">{error}</p>}
        <button className="button button-primary button-wide" disabled={busy}>{busy ? 'Please wait…' : mode === 'bootstrap' ? 'Create owner account' : 'Sign in'}</button>
        {mode === 'login' && <>
          <button type="button" className="recovery-link" disabled={busy} onClick={() => setRecovering(true)}>Forgot password?</button>
          <a className="button button-secondary button-wide guest-entry" href="/?account=1">Set new owner account</a>
          <a className="button button-secondary button-wide guest-entry" href="/?guest=1">Continue as Guest</a>
          <p className="guest-entry-note">Explore sample documents and AI chat in a separate, restricted demo.</p>

        </>}
      </form>}
      <div className="auth-assurance"><ShieldCheck size={16} /> Login uses a local session. Optional email recovery requires internet.</div>
    </div></section>
  </div>
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="field"><span>{label}</span>{children}</label>
}

function EmptyKnowledgeBases({ isAdmin, onCreate }: { isAdmin: boolean; onCreate: (name: string, description?: string) => Promise<void> }) {
  const [name, setName] = useState('Operations handbook')
  const [description, setDescription] = useState('Runbooks, policies, and service notes')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function submit(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('')
    try { await onCreate(name, description) } catch (cause) { setError(messageOf(cause)) } finally { setBusy(false) }
  }
  return <div className="empty-workspace"><div className="empty-mark"><LibraryBig size={25} /></div><h2>Start with a knowledge base</h2><p>Keep a set of approved documents together. Search results and citations always respect its members.</p>
    {isAdmin ? <form className="create-kb-form" onSubmit={submit}><Field label="Name"><input value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} /></Field><Field label="What belongs here?"><input value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} /></Field>{error && <p className="form-error">{error}</p>}<button className="button button-primary" disabled={busy}><Plus size={16} /> Create knowledge base</button></form> : <p className="muted-note">Ask an owner to add you to a knowledge base.</p>}
  </div>
}

function Overview({ kb, stats, model, documents, onView, onAsk, onCreate }: { kb: KnowledgeBase | null; stats: { documents: number; chunks: number; active_jobs: number }; model: ModelState | null; documents: DocumentRow[]; onView: (view: View) => void; onAsk: (text: string) => void; onCreate: (name: string, description?: string) => Promise<void> }) {
  const [text, setText] = useState('')
  const [showCreate, setShowCreate] = useState(false)
  const [name, setName] = useState('')
  const [error, setError] = useState('')
  const readyCount = documents.filter((item) => item.status === 'indexed').length
  return <div className="overview-grid">
    <section className="overview-main">
      {stats.documents === 0 ? <div className="first-source-panel"><div className="first-source-copy"><div className="document-glyph"><BookOpenText size={22} /></div><h2>Give your archive its first source.</h2><p>Upload a runbook, policy, or guide. NexusRAG keeps page and section references with every passage.</p><button className="button button-primary" onClick={() => onView('documents')}><FilePlus2 size={16} /> Add a document</button></div><div className="first-source-lines" aria-hidden="true"><span /><span /><span /><span /><span /><span /></div></div>
        : <>
          <form className="query-launch" onSubmit={(event) => { event.preventDefault(); if (text.trim()) onAsk(text.trim()) }}><span className="search-emblem"><Search size={19} /></span><div className="query-launch-copy"><strong>What do you need to know?</strong><span>Search across {stats.chunks} indexed passages in {kb?.name}.</span><div className="query-input-row"><input value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask a question from your sources…" aria-label="Ask your knowledge base" /><button className="button button-primary" disabled={!text.trim()}>Ask <ArrowUpRight size={15} /></button></div></div></form>
          <div className="prompt-suggestions"><span>Try asking</span><button onClick={() => onAsk('What should I check first when a deployment returns 503?')}>What to check for a 503 after deploy</button><button onClick={() => onAsk('How do I rotate the staging database credentials?')}>Staging credential rotation</button></div>
          <div className="section-heading"><div><h2>In this archive</h2><p>Recent sources available to you</p></div><button className="text-button" onClick={() => onView('documents')}>View documents</button></div>
          <DocumentList documents={documents.slice(0, 5)} onSource={() => onView('documents')} onDelete={() => undefined} onReindex={() => undefined} compact />
        </>}
      <div className="home-footnote"><ShieldCheck size={16} /><span>Only passages from this knowledge base are sent to the local model.</span><button aria-label="Privacy information" title="No external inference or analytics are enabled by default."><CircleHelp size={15} /></button></div>
    </section>
    <aside className="overview-side">
      <section className="fact-card"><div className="section-heading"><div><h2>Workspace pulse</h2><p>Live counts, no estimates</p></div><Activity size={18} /></div>
        <div className="pulse-row"><span className="pulse-icon"><LibraryBig size={16} /></span><div><strong>{readyCount}</strong><small>Indexed documents</small></div><span className="pulse-unit">of {stats.documents}</span></div>
        <div className="pulse-row"><span className="pulse-icon"><FileSearch2 size={16} /></span><div><strong>{stats.chunks}</strong><small>Searchable passages</small></div></div>
        <div className="pulse-row"><span className={`pulse-icon ${model?.connected && model.model_available ? 'icon-good' : ''}`}><Cpu size={16} /></span><div><strong>{model?.connected && model.model_available ? 'Ready' : 'Offline'}</strong><small>{model?.model ?? 'Local model'}</small></div></div>
      </section>
      <section className="attention-card"><span className="attention-icon"><SlidersHorizontal size={16} /></span><div><strong>{stats.active_jobs ? `${stats.active_jobs} indexing job${stats.active_jobs > 1 ? 's' : ''} in progress` : 'No jobs in progress'}</strong><p>{stats.active_jobs ? 'Track page and row processing in Documents.' : 'New uploads appear here while they are indexed.'}</p></div>{stats.active_jobs > 0 && <button onClick={() => onView('documents')} aria-label="View indexing jobs"><ArrowUpRight size={15} /></button>}</section>
      <section className="create-archive-card"><div className="create-archive-icon"><Plus size={17} /></div><div><strong>Separate a collection</strong><p>Keep policies apart from service runbooks.</p></div><button className="text-button" onClick={() => setShowCreate((value) => !value)}>{showCreate ? 'Close' : 'Create'}</button>
        {showCreate && <form className="inline-create" onSubmit={async (event) => { event.preventDefault(); setError(''); try { await onCreate(name); setName(''); setShowCreate(false) } catch (cause) { setError(messageOf(cause)) } }}><input value={name} onChange={(e) => setName(e.target.value)} required placeholder="Knowledge base name" aria-label="Knowledge base name" />{error && <small className="form-error">{error}</small>}<button className="button button-secondary">Save</button></form>}
      </section>
    </aside>
  </div>
}

function DocumentsView({ documents, jobs, canEdit, privateUpload, setPrivateUpload, onFiles, onDelete, onReindex, onSource }: { documents: DocumentRow[]; jobs: Job[]; canEdit: boolean; privateUpload: boolean; setPrivateUpload: (value: boolean) => void; onFiles: (files: FileList | File[]) => void; onDelete: (doc: DocumentRow) => void; onReindex: (doc: DocumentRow) => void; onSource: (citation: Citation) => void }) {
  const [dragging, setDragging] = useState(false)
  return <div className="documents-page">
    <section className={`upload-zone ${dragging ? 'dragging' : ''} ${!canEdit ? 'read-only' : ''}`} onDragOver={(event) => { event.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)} onDrop={(event) => { event.preventDefault(); setDragging(false); if (canEdit && event.dataTransfer.files.length) onFiles(event.dataTransfer.files) }}>
      <input id="document-input" type="file" accept=".pdf,.docx,.md,.txt,.csv" multiple disabled={!canEdit} onChange={(event) => { if (event.target.files?.length) onFiles(event.target.files); event.target.value = '' }} />
      <div className="upload-icon"><Upload size={20} /></div><div><strong>{canEdit ? 'Drop source documents here' : 'You have read access'}</strong><p>{canEdit ? 'PDF, DOCX, Markdown, text, or CSV · up to 25 MB each' : 'Ask an owner or editor if you need to add a source.'}</p></div>
      {canEdit && <button type="button" className="button button-secondary" onClick={() => document.getElementById('document-input')?.click()}>Browse files</button>}
      {canEdit && <label className="private-toggle"><input type="checkbox" checked={privateUpload} onChange={(event) => setPrivateUpload(event.target.checked)} /><span>Private to me and the app admin</span></label>}
    </section>
    {jobs.length > 0 && <section className="job-list" aria-label="Indexing progress"><div className="section-heading"><div><h2>Indexing progress</h2><p>Progress is saved locally and resumes after a restart.</p></div></div>{jobs.map((job) => <div className={`job-strip ${job.state === 'failed' ? 'job-failed' : ''}`} key={job.id}><span className={job.state === 'queued' || job.state === 'running' ? 'loading-ring' : 'job-state-dot'} /><div className="job-copy"><strong>{job.filename}</strong><p>{job.error || (job.state === 'completed' ? 'Index ready to search.' : job.state === 'queued' ? 'Waiting for the local worker.' : 'Extracting source text and building the local search index.')}</p>{job.state === 'running' && <div className="job-progress-track"><span style={{ width: `${job.progress}%` }} /></div>}</div><span className={`job-live ${job.state === 'failed' ? 'job-live-failed' : ''}`}>{job.state === 'completed' ? 'Ready' : job.state === 'failed' ? 'Failed' : `${job.progress}%`}</span></div>)}</section>}
    <div className="section-heading documents-list-heading"><div><h2>Source documents</h2><p>{documents.length} available in this knowledge base</p></div><span className="format-note">Original files are stored locally</span></div>
    <DocumentList documents={documents} canEdit={canEdit} onDelete={onDelete} onReindex={onReindex} onSource={onSource} />
    {documents.length === 0 && <div className="empty-inline"><FileSearch2 size={22} /><strong>No documents yet</strong><span>Add a source to create searchable passages.</span></div>}
  </div>
}

function DocumentList({ documents, canEdit = false, compact = false, onDelete, onReindex, onSource }: { documents: DocumentRow[]; canEdit?: boolean; compact?: boolean; onDelete: (doc: DocumentRow) => void; onReindex: (doc: DocumentRow) => void; onSource: (citation: Citation) => void }) {
  if (!documents.length) return <div className="document-table-empty">Your indexed documents will appear here.</div>
  return <div className={`document-list ${compact ? 'compact' : ''}`}>
    {!compact && <div className="document-list-head"><span>Document</span><span>State</span><span>Passages</span><span>Visibility</span><span>Actions</span></div>}
    {documents.map((item) => <div className="document-row" key={item.id}>
      <div className="document-name"><span className={`file-stamp ${item.filename.toLowerCase().endsWith('.pdf') ? 'pdf' : item.filename.toLowerCase().endsWith('.csv') ? 'csv' : ''}`}><BookOpenText size={16} /></span><div><strong>{item.filename}</strong><small>Version {item.version} · {new Date(item.created_at).toLocaleDateString()}</small></div></div>
      <span className={`state-pill ${item.status === 'indexed' ? 'state-ready' : item.status === 'failed' ? 'state-failed' : 'state-pending'}`}><i />{item.status === 'indexed' ? 'Indexed' : item.status === 'failed' ? 'Needs attention' : item.status}</span>
      <span className="row-count">{item.chunk_count}</span><span className="visibility-cell">{item.visibility === 'private' ? 'Private' : 'Knowledge base'}</span>
      <div className="row-actions">{item.status === 'indexed' && <button className="icon-button" onClick={() => onSource({ source_id: 'S1', document_id: item.id, filename: item.filename, chunk_id: '', viewer_url: '', snippet: '' })} title="Open source"><FileSearch2 size={16} /></button>}{canEdit && ['indexed', 'failed'].includes(item.status) && <button className="icon-button" onClick={() => onReindex(item)} title={item.status === 'failed' ? 'Retry indexing' : 'Reindex document'}><Activity size={16} /></button>}{canEdit && <button className="icon-button danger-quiet" onClick={() => onDelete(item)} title="Remove document"><X size={16} /></button>}</div>
    </div>)}
  </div>
}

function ChatView({ messages, sessions, currentSessionId, onSelectSession, onNewChat, query, setQuery, mode, setMode, busy, citations, onSubmit, onSource, onAsk }: { messages: ChatMessage[]; sessions: ChatSessionRow[]; currentSessionId: string; onSelectSession: (session: ChatSessionRow) => void; onNewChat: () => void; query: string; setQuery: (value: string) => void; mode: string; setMode: (value: string) => void; busy: boolean; citations: Citation[]; onSubmit: (event: FormEvent<HTMLFormElement>) => void; onSource: (item: Citation) => void; onAsk: (value: string) => void }) {
  return <div className="chat-layout">
    <section className="chat-column">
      <div className="chat-history-bar"><label><span>Conversation</span><select disabled={busy} value={currentSessionId} onChange={(event) => { if (!event.target.value) { onNewChat(); return }; const session = sessions.find((item) => item.id === event.target.value); if (session) onSelectSession(session) }} aria-label="Choose a conversation"><option value="">New conversation</option>{sessions.map((session) => <option key={session.id} value={session.id}>{session.title}</option>)}</select><ChevronDown size={14} /></label><button type="button" className="text-button" disabled={busy} onClick={onNewChat}><Plus size={15} />New chat</button></div>
      <div className="conversation-scroll">
        {messages.length === 0 ? <div className="chat-empty"><span className="chat-empty-mark"><MessageSquareText size={22} /></span><h2>Ask a question. Follow the evidence.</h2><p>Answers come from documents you can access. If the archive cannot support one, it will say so.</p><div className="suggested-prompts"><button onClick={() => onAsk('What should I check first when a deployment returns 503?')}><span>01</span><div><strong>Deployment check</strong><small>What to inspect after a 503 response</small></div><ArrowUpRight size={15} /></button><button onClick={() => onAsk('What is the documented process to rotate staging credentials?')}><span>02</span><div><strong>Find a procedure</strong><small>Locate a step-by-step runbook</small></div><ArrowUpRight size={15} /></button></div></div> : messages.map((message) => <article className={`message ${message.role}`} key={message.id}><div className="message-avatar">{message.role === 'user' ? 'Y' : <span>N</span>}</div><div className="message-body"><div className="message-meta"><strong>{message.role === 'user' ? 'You' : 'NexusRAG'}</strong>{message.latency_ms != null && <span>{message.latency_ms} ms</span>}</div><p>{message.content}</p>{message.role === 'assistant' && message.citations.length > 0 && <div className="citation-inline">{message.citations.map((item) => <button key={item.chunk_id} onClick={() => onSource(item)}><span>{item.source_id}</span>{item.filename} · {locationText(item)}</button>)}</div>}{message.role === 'assistant' && message.citations.length === 0 && message.content.includes('[S') && <div className="removed-source-note">A cited source was removed or is no longer available.</div>}</div></article>)}
        {busy && <div className="assistant-thinking"><span className="loading-ring" />Searching accessible passages…</div>}
      </div>
      <form className="composer" onSubmit={onSubmit}><div className="composer-tools"><label>Retrieval mode<select disabled={busy} value={mode} onChange={(event) => setMode(event.target.value)}><option value="hybrid">Hybrid</option><option value="dense">Dense only</option><option value="advanced">Advanced</option><option value="agentic">Adaptive</option><option value="search">Search only</option></select></label><span><ShieldCheck size={14} /> {mode === 'search' ? 'No LLM · unsaved' : 'Local model · source-only'}</span></div><div className="composer-input"><textarea disabled={busy} maxLength={4000} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Ask a question about this knowledge base…" aria-label="Your question" rows={2} onKeyDown={(event) => { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); event.currentTarget.form?.requestSubmit() } }} /><button className="send-button" disabled={busy || !query.trim()} aria-label="Send question"><ArrowUpRight size={19} /></button></div><div className="composer-caption">{mode === 'search' ? 'Open a ranked match to read the original text. Search results are not saved to history.' : 'Open each citation to verify the source. If Ollama is offline, choose Search only.'}</div></form>
    </section>
    <EvidenceRail citations={citations} onSource={onSource} />
  </div>
}

function EvidenceRail({ citations, onSource }: { citations: Citation[]; onSource: (item: Citation) => void }) {
  return <aside className="evidence-rail"><div className="evidence-heading"><div><h2>Evidence trail</h2><p>Sources attached to the latest answer</p></div><span className="evidence-mark"><FileSearch2 size={17} /></span></div>
    {!citations.length ? <div className="evidence-empty"><span className="evidence-empty-icon"><Search size={18} /></span><strong>No source selected</strong><p>Ask a question to see the passages used to answer it.</p></div> : <div className="evidence-stack">{citations.map((item) => <button className="evidence-card" key={item.chunk_id} onClick={() => onSource(item)}><span className="evidence-card-top"><span className="source-number">{item.source_id}</span><span>{locationText(item)}</span></span><strong>{item.filename}</strong><p>{item.snippet}</p><span className="evidence-open">Open source <ArrowUpRight size={13} /></span></button>)}</div>}
    <div className="evidence-rail-foot"><ShieldCheck size={14} /><span>Access checked before ranking and generation</span></div>
  </aside>
}

function IncidentView({ answer, busy, onSubmit, onSource }: { answer: ChatMessage | null; busy: boolean; onSubmit: (event: FormEvent<HTMLFormElement>) => void; onSource: (item: Citation) => void }) {
  return <div className="incident-layout"><section className="incident-form-card"><div className="incident-title"><span className="incident-icon"><Siren size={19} /></span><div><h2>Describe what happened</h2><p>Use a redacted error and the approved runbooks in this archive.</p></div></div>
      <form onSubmit={onSubmit} className="form-stack"><Field label="Incident summary"><textarea name="description" rows={3} minLength={2} required placeholder="Our FastAPI service started returning HTTP 503 after the latest deployment…" /></Field><Field label="Redacted logs"><textarea name="logs" rows={8} placeholder={'Paste relevant output. Remove passwords, tokens, customer details, and private keys first.\n\nExample: upstream health check returned status 503'} /></Field><div className="incident-safety"><ShieldCheck size={16} /><p>Logs are redacted for common token and credential patterns, then sent only to your local model. NexusRAG does not run commands or change production systems.</p></div><button className="button button-primary" disabled={busy}><Sparkles size={16} />{busy ? 'Reviewing runbooks…' : 'Review with local evidence'}</button></form>
    </section><section className="incident-result">{answer ? <><div className="section-heading"><div><h2>Suggested checks</h2><p>Evidence-grounded possibilities, not a live diagnosis</p></div><span className="suggestion-tag">Suggestions only</span></div><p className="incident-answer">{answer.content}</p><EvidenceRail citations={answer.citations} onSource={onSource} /></> : <div className="incident-empty"><span><Siren size={20} /></span><h2>Ready when you are</h2><p>Results stay empty until you submit a summary and there are relevant runbooks to retrieve.</p></div>}</section></div>
}

function EvaluationView({ isAdmin, current, runs, busy, onRun }: { isAdmin: boolean; current: Evaluation | null; runs: Evaluation[]; busy: boolean; onRun: () => void }) {
  if (!isAdmin) return <div className="locked-panel"><ShieldCheck size={20} /><h2>Owner access required</h2><p>Evaluation runs can use local compute and are available to the install owner.</p></div>
  const shown = current ?? runs[0]
  return <div className="evaluation-page"><section className="evaluation-intro"><div><span className="eyebrow-plain">Measured on this archive</span><h2>Compare retrieval on labeled questions.</h2><p>Runs use the synthetic answer/source labels in the repository. The first run includes embedding warm-up time.</p></div><button className="button button-primary" onClick={onRun} disabled={busy}><Gauge size={16} />{busy ? 'Running benchmark…' : 'Run evaluation'}</button></section>
    {shown ? <><section className="eval-summary-strip"><div><strong>{shown.dataset_size}</strong><span>Labeled queries</span></div><div><strong>{shown.created_at ? new Date(shown.created_at).toLocaleString() : 'Just now'}</strong><span>Run time</span></div><div><strong>{shown.memory_mb == null ? 'Not measured' : `${shown.memory_mb} MB`}</strong><span>Backend process RSS after run</span></div></section><div className="eval-table"><div className="eval-row eval-head"><span>Retrieval path</span><span>Recall@5</span><span>Recall@10</span><span>MRR@10</span><span>Latency p50</span><span>Latency p95</span><span>Missing-answer evidence abstention</span></div>{shown.methods.map((item) => <div className="eval-row" key={item.method}><strong>{item.method === 'dense' ? 'Dense only' : item.method === 'hybrid' ? 'Dense + FTS5 + RRF' : item.method === 'hybrid_rerank' ? 'Hybrid + optional reranker' : 'Bounded adaptive'}</strong><span>{formatMetric(item.recall_at_5)}</span><span>{formatMetric(item.recall_at_10)}</span><span>{formatMetric(item.mrr_at_10)}</span><span>{formatMs(item.latency_p50_ms)}</span><span>{formatMs(item.latency_p95_ms)}</span><span>{formatMetric(item.abstention_on_labeled_missing)}</span></div>)}</div><p className="eval-note"><CircleHelp size={15} />{shown.note} Abstention is a retrieval evidence-threshold proxy, not a scored generated answer.</p></> : <div className="evaluation-empty"><div className="evaluation-empty-rule"><span /><span /><span /></div><h2>No benchmark run yet</h2><p>Results will be computed from the selected knowledge base and labeled synthetic query set. Until then, each metric is not measured.</p><button className="button button-secondary" onClick={onRun} disabled={busy}>{busy ? 'Running…' : 'Run the first comparison'}</button></div>}
  </div>
}

function formatMetric(value: number | null) { return value == null ? 'NOT MEASURED' : `${(value * 100).toFixed(1)}%` }
function formatMs(value: number | null) { return value == null ? 'NOT MEASURED' : `${Math.round(value)} ms` }

function KnowledgeBaseActions({ kb, onChanged }: { kb: KnowledgeBase; onChanged: () => Promise<void> }) {
  const [name, setName] = useState(kb.name)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => setName(kb.name), [kb.name])
  if (kb.role !== 'owner') return null
  async function save(event: FormEvent) {
    event.preventDefault(); setBusy(true); setError('')
    try { await api(`/knowledge-bases/${kb.id}`, { method: 'PATCH', body: { name, description: kb.description } }); await onChanged() }
    catch (cause) { setError(messageOf(cause)) } finally { setBusy(false) }
  }
  async function remove() {
    if (!window.confirm(`Delete ${kb.name}, including its documents and conversations?`)) return
    setBusy(true); setError('')
    try { await api(`/knowledge-bases/${kb.id}`, { method: 'DELETE' }); await onChanged() }
    catch (cause) { setError(messageOf(cause)) } finally { setBusy(false) }
  }
  return <section className="settings-main"><h2>Manage knowledge base</h2><form className="inline-form" onSubmit={save}><Field label="Knowledge base name"><input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required /></Field><button className="button button-secondary" disabled={busy}>Save name</button><button type="button" className="button button-secondary" onClick={remove} disabled={busy}>Delete knowledge base</button></form>{error && <p role="alert">{error}</p>}</section>
}

function AccessView({ user, kb, isAdmin }: { user: User; kb: KnowledgeBase; isAdmin: boolean }) {
  const [users, setUsers] = useState<Array<{ id: string; email: string; display_name: string; role: string; active: boolean }>>([])
  const [members, setMembers] = useState<Array<{ user_id: string; email: string; display_name: string; role: string }>>([])
  const [feedback, setFeedback] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const reload = useCallback(async () => {
    if (isAdmin) setUsers(await api('/admin/users'))
    if (kb) setMembers(await api(`/knowledge-bases/${kb.id}/members`))
  }, [isAdmin, kb])
  useEffect(() => { void reload().catch(() => setMembers([])) }, [reload])
  async function createAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); setBusy(true); setError(''); setFeedback('')
    const form = event.currentTarget
    const body = Object.fromEntries(new FormData(form).entries())
    try { await api('/admin/users', { method: 'POST', body }); setFeedback('Account created. Share the initial password securely.'); form.reset(); await reload() }
    catch (cause) { setError(messageOf(cause)) } finally { setBusy(false) }
  }
  async function addMember(event: FormEvent<HTMLFormElement>) {
    event.preventDefault(); if (!kb) return
    const form = event.currentTarget
    setBusy(true); setError(''); setFeedback('')
    const data = new FormData(event.currentTarget)
    try { await api(`/knowledge-bases/${kb.id}/members`, { method: 'POST', body: { email: data.get('email'), role: data.get('role') } }); setFeedback('Member added to this knowledge base.'); form.reset(); await reload() }
    catch (cause) { setError(messageOf(cause)) } finally { setBusy(false) }
  }
  return <div className="access-grid"><section className="access-main"><div className="section-heading"><div><h2>Members of {kb.name}</h2><p>Each person sees only the documents their access allows.</p></div><span className="role-badge">Your role · {kb.role}</span></div><div className="member-list">{members.map((member) => <div className="member-row" key={member.user_id}><span className="avatar muted-avatar">{member.display_name.slice(0, 1).toUpperCase()}</span><div><strong>{member.display_name}</strong><small>{member.email}</small></div><span className="state-pill state-ready">{member.role}</span></div>)}{members.length === 0 && <div className="document-table-empty">No member list is available for this role.</div>}</div>
      {kb.role === 'owner' && <form className="inline-form access-add-form" onSubmit={addMember}><Field label="Add an existing account"><input name="email" type="email" required placeholder="teammate@company.com" /></Field><Field label="Access"><select name="role"><option value="viewer">Viewer · search and read</option><option value="editor">Editor · add and remove docs</option></select></Field><button className="button button-secondary" disabled={busy}><Plus size={15} /> Add member</button></form>}
    </section><aside className="access-side">{isAdmin ? <><div className="section-heading"><div><h2>New account</h2><p>Create a local login</p></div><KeyRound size={17} /></div><form className="form-stack" onSubmit={createAccount}><Field label="Name"><input name="display_name" required maxLength={120} /></Field><Field label="Email"><input name="email" type="email" required /></Field><Field label="Initial password"><input name="password" type="password" minLength={6} required /></Field><button className="button button-primary" disabled={busy}>Create account</button></form><div className="account-list">{users.map((account) => <div key={account.id}><span>{account.display_name}</span><small>{account.role}</small></div>)}</div></> : <div className="access-help"><ShieldCheck size={19} /><h3>Your account</h3><p>{user.display_name} · {user.email}</p><p>Only the install owner can create accounts. A knowledge-base owner can grant access to an existing account.</p></div>}</aside>{(error || feedback) && <p className={error ? 'form-error access-feedback' : 'access-feedback'} role={error ? 'alert' : 'status'}>{error || feedback}</p>}</div>
}

function SettingsView({ model, kb, stats, onRefresh }: { model: ModelState | null; kb: KnowledgeBase; stats: { documents: number; chunks: number; active_jobs: number }; onRefresh: () => void }) {
  const hardware = model?.hardware
  const gpuText = hardware?.gpus.length ? hardware.gpus.map((gpu) => `${gpu.name}${gpu.memory_total_mb ? ` · ${gpu.memory_total_mb} MB` : ''}`).join(', ') : hardware?.gpu_detection === 'none_found' ? 'No NVIDIA GPU detected' : 'NVIDIA GPU status unavailable'
  return (
    <div className="settings-grid">
      <section className="settings-main">
        <div className="settings-card-head">
          <span className={`settings-icon ${model?.connected ? 'icon-good' : ''}`}><Cpu size={18} /></span>
          <div><h2>Local inference</h2><p>All model calls stay on the configured localhost endpoint.</p></div>
          <span className={`state-pill ${model?.connected && model?.model_available ? 'state-ready' : 'state-pending'}`}><i />{model?.connected && model?.model_available ? 'Ready' : 'Not ready'}</span>
        </div>
        <div className="setting-line"><span>Provider</span><strong>Ollama · localhost</strong></div>
        <div className="setting-line"><span>Model</span><strong>{model?.model ?? 'Not configured'}</strong></div>
        <div className="setting-line"><span>Profile</span><strong>{model?.profile ?? 'lite'}</strong></div>
        <div className="setting-line"><span>Embedding</span><strong>BAAI/bge-small-en-v1.5</strong></div>
        <div className="setting-line"><span>Reranker</span><strong>Optional · CPU</strong></div>
        {!model?.connected && <div className="settings-guidance"><strong>Ollama is not responding.</strong><span>Start Ollama, then pull the configured model with <code>ollama pull {model?.model ?? 'qwen2.5:1.5b-instruct-q4_K_M'}</code>.</span></div>}
        {model?.connected && !model.model_available && <div className="settings-guidance"><strong>The configured model tag is missing.</strong><span>Pull it with <code>ollama pull {model?.model}</code>, or update <code>LLM_MODEL</code> in <code>.env</code>.</span></div>}
        <button className="button button-secondary" onClick={onRefresh}><Activity size={15} /> Refresh status</button>
      </section>
      <aside className="settings-side">
        <div className="section-heading"><div><h2>This device</h2><p>Detected hardware</p></div><Cpu size={17} /></div>
        <div className="setting-line"><span>Platform</span><strong>{hardware?.platform ?? 'Not detected'}</strong></div>
        <div className="setting-line"><span>CPU threads</span><strong>{hardware?.logical_cpu_threads ?? 'Not detected'}</strong></div>
        <div className="setting-line"><span>Installed RAM</span><strong>{hardware?.ram_total_gb ? `${hardware.ram_total_gb} GB` : 'Not detected'}</strong></div>
        <div className="setting-line"><span>GPU</span><strong>{gpuText}</strong></div>
        <div className="storage-note"><ShieldCheck size={15} /><p>{hardware?.note ?? 'Ollama controls GPU offload; no VRAM is assumed.'}</p></div>
      </aside>
      <aside className="settings-side">
        <div className="section-heading"><div><h2>Index storage</h2><p>This knowledge base</p></div><Archive size={17} /></div>
        <div className="setting-line"><span>Collection</span><strong>{kb.name}</strong></div>
        <div className="setting-line"><span>Documents</span><strong>{stats.documents}</strong></div>
        <div className="setting-line"><span>Passages</span><strong>{stats.chunks}</strong></div>
        <div className="setting-line"><span>Indexing jobs</span><strong>{stats.active_jobs}</strong></div>
        <div className="storage-note"><ShieldCheck size={15} /><p>SQLite, FAISS, source files, and model cache live under the local data folder. They are not encrypted automatically by the app.</p></div>
      </aside>
    </div>
  )
}

function SourceModal({ preview, error, onClose }: { preview: SourcePreview; error: string; onClose: () => void }) {
  useEffect(() => { const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') onClose() }; window.addEventListener('keydown', onKey); return () => window.removeEventListener('keydown', onKey) }, [onClose])
  return <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}><section className="source-modal" role="dialog" aria-modal="true" aria-labelledby="source-title"><header><div><span className="source-modal-icon"><FileSearch2 size={17} /></span><div><h2 id="source-title">Source passage</h2><p>{preview.filename}{preview.page ? ` · page ${preview.page}` : preview.row ? ` · row ${preview.row}` : preview.section ? ` · ${preview.section}` : ''}</p></div></div><button className="icon-button" onClick={onClose} aria-label="Close source"><X size={18} /></button></header>{error ? <div className="source-removed"><Archive size={22} /><strong>This source is no longer available.</strong><p>{error}</p></div> : <div className="source-content"><div className="source-document-label"><span>Authorized original text</span><ShieldCheck size={14} /></div><pre>{preview.source_text}</pre><div className="source-highlight"><strong>Cited passage</strong><p>{preview.highlight}</p></div></div>}<footer><span>Opened through an authenticated source link</span><button className="button button-secondary" onClick={onClose}>Close</button></footer></section></div>
}

export default App
