import { useState, type FormEvent } from 'react'
import { api } from './api'
import './password-recovery.css'

export function PasswordRecovery({ onBack }: { onBack: () => void }) {
  const [stage, setStage] = useState<'request' | 'confirm' | 'done'>('request')
  const [email, setEmail] = useState('')
  const [code, setCode] = useState('')
  const [password, setPassword] = useState('')
  const [confirmation, setConfirmation] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [resendAt, setResendAt] = useState(0)

  function describe(cause: unknown) {
    return cause instanceof Error ? cause.message : 'Recovery failed. Try again.'
  }

  async function requestCode(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    if (Date.now() < resendAt) { setError('Wait 60 seconds before requesting another code.'); return }
    setBusy(true); setError(''); setNotice('')
    try {
      const result = await api<{message: string; resend_after: number}>('/auth/password-reset/request',
        { method: 'POST', body: { email } })
      setNotice(result.message)
      setResendAt(Date.now() + result.resend_after * 1000)
      setCode(''); setPassword(''); setConfirmation(''); setStage('confirm')
    } catch (cause) { setError(describe(cause)) }
    finally { setBusy(false) }
  }

  async function reset(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    setError('')
    if (password !== confirmation) { setError('Passwords do not match.'); return }
    setBusy(true); setNotice('')
    try {
      const result = await api<{message: string}>('/auth/password-reset/confirm',
        { method: 'POST', body: { email, code, password } })
      setNotice(result.message); setCode(''); setPassword(''); setConfirmation(''); setStage('done')
    } catch (cause) { setError(describe(cause)) }
    finally { setBusy(false) }
  }

  return <div className="recovery-flow">
    {stage === 'request' && <form className="form-stack" onSubmit={requestCode}>
      <label className="field"><span>Registered email</span><input type="email" autoComplete="email" required maxLength={254} value={email} onChange={e => setEmail(e.target.value)} /></label>
      <button className="button button-primary button-wide" disabled={busy}>{busy ? 'Requesting code…' : 'Send OTP'}</button>
    </form>}
    {stage === 'confirm' && <>
      <p className="recovery-hint">Check the inbox and spam folder for <strong>{email}</strong>. Codes expire after 10 minutes.</p>
      <form className="form-stack" onSubmit={reset}>
        <label className="field"><span>6-digit OTP</span><input inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required value={code} onChange={e => setCode(e.target.value.replace(/[^0-9]/g, ''))} /></label>
        <label className="field"><span>New password (12+ characters)</span><input type="password" autoComplete="new-password" minLength={12} maxLength={200} required value={password} onChange={e => setPassword(e.target.value)} /></label>
        <label className="field"><span>Confirm new password</span><input type="password" autoComplete="new-password" minLength={12} maxLength={200} required value={confirmation} onChange={e => setConfirmation(e.target.value)} /></label>
        <button className="button button-primary button-wide" disabled={busy}>{busy ? 'Resetting…' : 'Reset password'}</button>
      </form>
      <form onSubmit={requestCode}><button className="recovery-link" disabled={busy}>Resend OTP</button></form>
      <button type="button" className="recovery-link" disabled={busy} onClick={() => { setStage('request'); setResendAt(0); setCode(''); setPassword(''); setConfirmation(''); setError(''); setNotice('') }}>Use another email</button>
    </>}
    {notice && <p className="recovery-notice" role="status">{notice}</p>}
    {error && <p className="form-error recovery-error" role="alert">{error}</p>}
    <button type="button" className="recovery-link" disabled={busy} onClick={onBack}>Back to sign in</button>
  </div>
}
