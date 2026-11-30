import { useState } from 'react'
import { acceptInvite, acceptReset, login } from './api.js'
import { clearFragment, describeError, waitText } from './flow.js'
import { useCountdown } from './hooks.js'

export const MIN_PASSWORD = 12

export function Shell({ children, wide = false }) {
  return (
    <div className="gate">
      <div className={`card gate-card${wide ? ' wide' : ''}`}>
        <h1>Evidence-Budgeted Retrieval</h1>
        <p className="muted">Fact lookup over your own documents, with verified citations and honest abstention.</p>
        {children}
      </div>
      <p className="muted small gate-foot">Private, invitation-only workspace. Your documents and questions are visible only to you.</p>
    </div>
  )
}

function Problem({ problem, left }) {
  if (!problem) return null
  return (
    <div className="note error" role="alert">
      <strong>{problem.title}.</strong> {problem.text}
      {problem.retryAfter ? <> {left > 0 ? `You can try again in ${waitText(left)}.` : 'You can try again now.'}</> : null}
    </div>
  )
}

function PasswordFields({ password, setPassword, confirm, setConfirm, show, setShow }) {
  const mismatch = confirm.length > 0 && confirm !== password
  return (
    <>
      <label>
        New password
        <input type={show ? 'text' : 'password'} autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} minLength={MIN_PASSWORD} maxLength={128} required />
      </label>
      <label>
        Repeat the password
        <input type={show ? 'text' : 'password'} autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} required aria-invalid={mismatch} />
      </label>
      <label className="check">
        <input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> Show the password
      </label>
      <p className={`small ${mismatch ? 'text-bad' : 'muted'}`}>{mismatch ? 'The two passwords differ.' : `At least ${MIN_PASSWORD} characters. A short phrase of several words is fine.`}</p>
    </>
  )
}

export function LoginScreen({ onSignedIn, notice = null }) {
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState(null)
  const left = useCountdown(problem && problem.retryAfter)

  async function submit(event) {
    event.preventDefault()
    setBusy(true)
    setProblem(null)
    try {
      const result = await login(email.trim(), password)
      setPassword('')
      onSignedIn(result.user)
    } catch (error) {
      setProblem(describeError(error))
    } finally {
      setBusy(false)
    }
  }

  const waiting = Boolean(problem && problem.retryAfter && left > 0)
  return (
    <Shell>
      <h2>Sign in</h2>
      {notice && <p className="note warn" role="status">{notice}</p>}
      <form onSubmit={submit} className="stack">
        <label>
          E-mail address
          <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={254} required autoFocus />
        </label>
        <label>
          Password
          <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} maxLength={1000} required />
        </label>
        <button type="submit" disabled={busy || waiting || !email.trim() || !password}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
        <Problem problem={problem} left={left} />
      </form>
      <p className="muted small">Accounts are created by invitation only. If you were sent a link, open it to set your password. Forgot your password? Ask the administrator for a reset link.</p>
    </Shell>
  )
}

export function InviteScreen({ token, onDone, onCancel }) {
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState(null)
  const left = useCountdown(problem && problem.retryAfter)

  async function submit(event) {
    event.preventDefault()
    if (password !== confirm) return
    setBusy(true)
    setProblem(null)
    try {
      const result = await acceptInvite(token, password, name.trim())
      clearFragment() // the one-time token is used up; take it out of the address bar and history
      setPassword('')
      setConfirm('')
      onDone(result.user)
    } catch (error) {
      setProblem(describeError(error))
    } finally {
      setBusy(false)
    }
  }

  if (!token) return <BrokenLink onCancel={onCancel} />
  return (
    <Shell>
      <h2>Welcome — set up your account</h2>
      <p className="muted small">You were invited to this workspace. Choose a password; your e-mail address is already set by the invitation.</p>
      <form onSubmit={submit} className="stack">
        <label>
          Your name (optional)
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} autoComplete="name" />
        </label>
        <PasswordFields password={password} setPassword={setPassword} confirm={confirm} setConfirm={setConfirm} show={show} setShow={setShow} />
        <button type="submit" disabled={busy || password.length < MIN_PASSWORD || password !== confirm || Boolean(problem && problem.retryAfter && left > 0)}>
          {busy ? 'Creating your account…' : 'Create account and sign in'}
        </button>
        <Problem problem={problem} left={left} />
      </form>
      <p className="small"><button className="link plain" onClick={onCancel}>I already have an account</button></p>
    </Shell>
  )
}

export function ResetScreen({ token, onCancel }) {
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [show, setShow] = useState(false)
  const [busy, setBusy] = useState(false)
  const [problem, setProblem] = useState(null)
  const [done, setDone] = useState(false)
  const left = useCountdown(problem && problem.retryAfter)

  async function submit(event) {
    event.preventDefault()
    if (password !== confirm) return
    setBusy(true)
    setProblem(null)
    try {
      await acceptReset(token, password)
      clearFragment()
      setPassword('')
      setConfirm('')
      setDone(true)
    } catch (error) {
      setProblem(describeError(error))
    } finally {
      setBusy(false)
    }
  }

  if (!token) return <BrokenLink onCancel={onCancel} />
  if (done) {
    return (
      <Shell>
        <h2>Password changed</h2>
        <p className="note ok" role="status">Your new password is set and every other session of your account was ended.</p>
        <button onClick={onCancel}>Go to sign in</button>
      </Shell>
    )
  }
  return (
    <Shell>
      <h2>Choose a new password</h2>
      <form onSubmit={submit} className="stack">
        <PasswordFields password={password} setPassword={setPassword} confirm={confirm} setConfirm={setConfirm} show={show} setShow={setShow} />
        <button type="submit" disabled={busy || password.length < MIN_PASSWORD || password !== confirm || Boolean(problem && problem.retryAfter && left > 0)}>
          {busy ? 'Saving…' : 'Set the new password'}
        </button>
        <Problem problem={problem} left={left} />
      </form>
      <p className="small"><button className="link plain" onClick={onCancel}>Back to sign in</button></p>
    </Shell>
  )
}

export function BrokenLink({ onCancel }) {
  return (
    <Shell>
      <h2>This link is not valid</h2>
      <p className="note error" role="alert">The link is incomplete or damaged. Ask the administrator for a new one.</p>
      <button onClick={onCancel}>Go to sign in</button>
    </Shell>
  )
}
