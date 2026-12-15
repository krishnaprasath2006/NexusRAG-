import { useEffect, useState, type FormEvent } from 'react'
import { api, ApiError } from './api'

type DemoSource = { source_id: string; filename: string; section: string; text: string }
type DemoStart = { expires_in: number; remaining: number; documents: DemoSource[] }
type DemoAnswer = { answer: string; citations: DemoSource[]; remaining: number }
type Turn = DemoAnswer & { question: string }

let startPromise: Promise<DemoStart> | undefined
function startDemo() {
  startPromise ??= api<DemoStart>('/guest/start', { method: 'POST' })
  return startPromise
}

export function GuestWorkspace() {
  const [sources, setSources] = useState<DemoSource[]>([])
  const [remaining, setRemaining] = useState(0)
  const [ready, setReady] = useState(false)
  const [busy, setBusy] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const [error, setError] = useState('')
  const [question, setQuestion] = useState('')
  const [turns, setTurns] = useState<Turn[]>([])
  const [sourceId, setSourceId] = useState('')
  const source = sources.find(item => item.source_id === sourceId)

  useEffect(() => {
    let active = true
    startDemo().then(result => {
      if (active) {
        setSources(result.documents); setRemaining(result.remaining); setReady(true)
      }
    }).catch(cause => {
      if (active) setError(cause instanceof Error ? cause.message : 'Could not start the demo.')
    })
    return () => { active = false }
  }, [])

  async function ask(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const query = question.trim()
    if (!query || busy || !remaining || leaving) return
    setBusy(true); setError('')
    try {
      const result = await api<DemoAnswer>('/guest/ask', { method: 'POST', body: { query } })
      setTurns(current => [...current, { ...result, question: query }])
      setRemaining(result.remaining); setQuestion('')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Demo question failed.')
      if (cause instanceof ApiError && cause.status === 401) setReady(false)
      else {
        try { setRemaining((await api<{ remaining: number }>('/guest/documents')).remaining) } catch { /* preserve error */ }
      }
    } finally { setBusy(false) }
  }

  async function leave() {
    if (leaving) return
    setLeaving(true); setError('')
    try {
      await api('/guest/logout', { method: 'POST' })
      window.location.replace('/')
    } catch (cause) {
      setLeaving(false)
      setError(cause instanceof Error ? cause.message : 'Could not end the demo. Retry or close this tab.')
    }
  }

  return <main className="guest-workspace">
    <header className="guest-header">
      <div className="brand-lockup"><span className="brand-glyph">N</span><div><strong>NexusRAG</strong><small>Edge archive</small></div></div>
      <button className="button button-secondary" onClick={() => void leave()} disabled={leaving}>{leaving ? 'Ending demo…' : 'Back to sign in'}</button>
    </header>
    <div className="guest-intro"><span className="guest-label">GUEST · READ-ONLY DEMO</span>
      <h1>Explore the demo workspace</h1>
      <p>Ask the local AI about fictional sample documents. Your private workspace, uploads and account settings are not available in this mode.</p>
      <p className="guest-meta">30-minute session · {remaining} questions remaining · No saved chat history</p>
    </div>
    {error && <p className="form-error guest-error" role="alert">{error}</p>}
    {!ready ? <p role="status">{error ? 'Start a new demo from the sign-in page.' : 'Preparing demo sources…'}</p> :
      <div className="guest-grid">
        <section className="guest-panel" aria-labelledby="guest-sources-title">
          <h2 id="guest-sources-title">Sample knowledge base</h2>
          <p>Four synthetic sources from the fictional Atlas service.</p>
          {sources.map(doc => <button key={doc.source_id} type="button" className="guest-source" onClick={() => setSourceId(doc.source_id)} aria-expanded={sourceId === doc.source_id}><strong>{doc.filename}</strong><span>{doc.section}</span></button>)}
          {source && <div className="guest-preview"><h3>{source.filename}</h3><p>{source.text}</p><button className="button button-secondary" onClick={() => setSourceId('')}>Close source</button></div>}
        </section>
        <section className="guest-panel" aria-labelledby="guest-chat-title">
          <h2 id="guest-chat-title">Ask the archive</h2>
          <div className="guest-suggestions">
            {['What should I check for HTTP 503?', 'How long are backups kept?', 'When are knowledge documents reviewed?'].map(prompt =>
              <button className="button button-secondary" type="button" key={prompt} onClick={() => setQuestion(prompt)} disabled={busy || !remaining}>{prompt}</button>)}
          </div>
          <div className="guest-turns" aria-live="polite">
            {turns.map((turn, index) => <article className="guest-turn" key={index}><strong>You</strong><p>{turn.question}</p><strong>NexusRAG</strong><p>{turn.answer}</p>
              {turn.citations.map(cite => <button key={cite.source_id} type="button" className="guest-citation" onClick={() => setSourceId(cite.source_id)}>[{cite.source_id}] {cite.filename}</button>)}</article>)}
          </div>
          <form className="form-stack" onSubmit={ask}><label className="field"><span>Your demo question</span><textarea value={question} onChange={event => setQuestion(event.target.value)} maxLength={500} required rows={3} disabled={busy || !remaining || leaving} /></label>
            <button className="button button-primary" disabled={busy || !question.trim() || !remaining || leaving}>{busy ? 'Searching demo sources…' : 'Ask demo AI'}</button>
          </form>
        </section>
      </div>}
  </main>
}
