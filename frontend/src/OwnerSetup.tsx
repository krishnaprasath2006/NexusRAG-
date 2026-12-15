import { useEffect, useState, type FormEvent } from 'react'
import { api, type User } from './api'
import './owner-setup.css'

export function OwnerSetup() {
  const [state, setState] = useState<'loading' | 'allowed' | 'denied' | 'done'>('loading')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [accepted, setAccepted] = useState(false)
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    api<{ user: User }>('/auth/me').then(result => {
      if (active) setState(result.user.role === 'admin' ? 'allowed' : 'denied')
    }).catch(() => { if (active) setState('denied') })
    return () => { active = false }
  }, [])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !accepted) return
    if (password !== confirm) { setError('Passwords do not match.'); return }
    setBusy(true); setError('')
    try {
      await api('/auth/owner-credentials', { method: 'POST', body: { email, password } })
      setPassword(''); setConfirm(''); setEmail(''); setState('done')
    } catch (cause) { setError(cause instanceof Error ? cause.message : 'Could not save the new account.') }
    finally { setBusy(false) }
  }

  return <main className="owner-setup-page"><section className="owner-setup-card">
    <div className="brand-lockup"><span className="brand-glyph">N</span><div><strong>NexusRAG</strong><small>Owner account setup</small></div></div>
    <h1>Set new owner account</h1>
    {state === 'loading' && <p role="status">Checking local owner authorization…</p>}
    {state === 'denied' && <><p>For your protection, this page requires an existing owner session. No old password is needed if you use the local desktop launcher.</p><p>Close the running NexusRAG server, then double-click <strong>Set-New-Account.cmd</strong> in your project folder. The authorized browser setup opens automatically.</p><a className="button button-secondary button-wide guest-entry" href="/">Back to sign in</a></>}
    {state === 'allowed' && <>
      <p>Choose your new email and password. The old login will stop working after you save. Your existing documents and chat history stay in your workspace.</p>
      <form className="form-stack" onSubmit={save}>
        <label className="field"><span>New email</span><input type="email" autoComplete="email" required maxLength={254} value={email} onChange={e => setEmail(e.target.value)} disabled={busy}/></label>
        <label className="field"><span>New password (6+ characters)</span><input type={show ? 'text' : 'password'} autoComplete="new-password" required minLength={6} maxLength={200} value={password} onChange={e => setPassword(e.target.value)} disabled={busy}/></label>
        <label className="field"><span>Confirm password</span><input type={show ? 'text' : 'password'} autoComplete="new-password" required minLength={6} maxLength={200} value={confirm} onChange={e => setConfirm(e.target.value)} disabled={busy}/></label>
        <label className="password-toggle"><input type="checkbox" checked={show} onChange={e => setShow(e.target.checked)}/> Show password</label>
        <label className="password-toggle"><input type="checkbox" required checked={accepted} onChange={e => setAccepted(e.target.checked)}/> Replace my old owner credentials</label>
        <p className="guest-entry-note">Six characters are allowed. A longer unique password is safer.</p>
        {error && <p className="form-error" role="alert">{error}</p>}
        <button className="button button-primary button-wide" disabled={busy || !accepted}>{busy ? 'Backing up and saving…' : 'Save new account'}</button>
        <a className="button button-secondary button-wide guest-entry" href="/">Cancel</a>
      </form>
    </>}
    {state === 'done' && <><p role="status"><strong>New owner credentials saved.</strong></p><p>Previous credentials and sessions are invalid. Sign in with your new email and password.</p><a className="button button-primary button-wide guest-entry" href="/">Sign in</a></>}
  </section></main>
}
