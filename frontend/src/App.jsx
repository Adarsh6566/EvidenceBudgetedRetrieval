import { useCallback, useEffect, useState } from 'react'
import { getMe, logout, setUnauthorizedHandler } from './api.js'
import { InviteScreen, LoginScreen, ResetScreen, Shell } from './auth.jsx'
import { clearFragment, describeError, parseFragment } from './flow.js'
import Workspace from './workspace.jsx'

// The components the tests (and the rest of the UI) import from here.
export { CATEGORY, Header, Result } from './results.jsx'

// boot -> (anonymous | ready | down). A one-time link in the URL fragment takes precedence over everything: it is the page the visitor came for.
export default function App() {
  const [phase, setPhase] = useState('boot')
  const [user, setUser] = useState(null)
  const [notice, setNotice] = useState(null)
  const [link, setLink] = useState(() => parseFragment(window.location.hash))
  const [downReason, setDownReason] = useState(null)

  const endSession = useCallback((message) => {
    setUser(null)
    setPhase('anonymous')
    setNotice(message || null)
  }, [])

  // Any call that finds the session gone (expired, revoked, account removed) returns the user to the sign-in screen, whatever they were doing.
  useEffect(() => {
    setUnauthorizedHandler(() => endSession('Your session has ended. Please sign in again.'))
    return () => setUnauthorizedHandler(null)
  }, [endSession])

  useEffect(() => {
    const onHash = () => setLink(parseFragment(window.location.hash))
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const boot = useCallback(async () => {
    setPhase('boot')
    try {
      const me = await getMe()
      setUser(me.user)
      setPhase('ready')
    } catch (error) {
      if (error.status === 401) {
        setPhase('anonymous')
      } else {
        setDownReason(describeError(error).text)
        setPhase('down')
      }
    }
  }, [])

  useEffect(() => {
    boot()
  }, [boot])

  async function signOut() {
    try {
      await logout()
    } catch {
      /* the session may already be gone; either way the user leaves */
    }
    endSession(null)
  }

  const leaveLink = () => {
    clearFragment()
    setLink(null)
  }

  if (link && link.kind === 'invite') {
    return (
      <InviteScreen
        token={link.token}
        onCancel={leaveLink}
        onDone={(newUser) => {
          setUser(newUser)
          setNotice(null)
          setLink(null)
          setPhase('ready')
        }}
      />
    )
  }
  if (link && link.kind === 'reset') return <ResetScreen token={link.token} onCancel={leaveLink} />
  if (phase === 'boot') {
    return (
      <Shell>
        <p className="muted skeleton" role="status">Loading…</p>
      </Shell>
    )
  }
  if (phase === 'down') {
    return (
      <Shell>
        <h2>The service is not reachable</h2>
        <p className="note error" role="alert">{downReason}</p>
        <button onClick={boot}>Try again</button>
      </Shell>
    )
  }
  if (phase === 'anonymous') {
    return (
      <LoginScreen
        notice={notice}
        onSignedIn={(signedIn) => {
          setUser(signedIn)
          setNotice(null)
          setPhase('ready')
        }}
      />
    )
  }
  return <Workspace user={user} onLogout={user && user.local ? null : signOut} />
}
