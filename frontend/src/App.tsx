import { useEffect, useState } from 'react'
import { AuthError, getSession, logout, type Context, type Session } from './auth/api'
import { Login } from './auth/Login'
import { ChangePassword } from './auth/ChangePassword'
import { Workspace } from './workspace/Workspace'
import { Registration } from './registration/Registration'
import { PlatformShell } from './applications/PlatformShell'
import { OwnerActivationPage } from './activation/OwnerActivationPage'
import { InviteAcceptPage } from './invitations/InviteAcceptPage'
import { ErrorBoundary } from './components/ErrorBoundary'

const INVITE_PATH_RE = /^\/invite\/([^/]+)\/?$/

function readInviteToken(pathname: string): string | null {
  const match = pathname.match(INVITE_PATH_RE)
  if (!match) return null
  try {
    return decodeURIComponent(match[1])
  } catch {
    return match[1]
  }
}

// Cross-context links load a fresh document. Only the current context is restored.
const context: Context = location.pathname.split('/')[1] === 'platform' ? 'platform' : 'org'
const loginPath = '/' + context + '/login'
const home = context === 'platform' ? '/platform/applications' : '/org/overview'

function enterWorkspace() {
  const path = location.pathname.replace(/\/$/, '')
  if (path === loginPath || !path || path === '/org' || path === '/platform') {
    history.replaceState(null, '', home)
  }
}

export function App() {
  const path = location.pathname.replace(/\/$/, '')
  if (path === '/company/register') {
    return (
      <ErrorBoundary>
        <Registration />
      </ErrorBoundary>
    )
  }
  if (path === '/activate-owner') {
    return (
      <ErrorBoundary>
        <OwnerActivationPage />
      </ErrorBoundary>
    )
  }
  const inviteToken = readInviteToken(location.pathname)
  if (inviteToken !== null) {
    return (
      <ErrorBoundary>
        <InviteAcceptPage token={inviteToken} />
      </ErrorBoundary>
    )
  }
  return (
    <ErrorBoundary>
      <SessionApp />
    </ErrorBoundary>
  )
}

function SessionApp() {
  const [session, setSession] = useState<Session | null>()
  const [message, setMessage] = useState('')
  const [signingOut, setSigningOut] = useState(false)
  const [passwordChanged, setPasswordChanged] = useState(false)
  const signedIn = Boolean(session)
  const signedOut = session === null

  useEffect(() => {
    if (signingOut || signedOut) return
    const controller = new AbortController()
    let checking = false
    async function restore() {
      if (checking || (signedIn && document.hidden)) return
      checking = true
      try {
        const current = await getSession(context, controller.signal)
        if (controller.signal.aborted) return
        enterWorkspace()
        setSession(current)
        setMessage('')
      } catch (error) {
        if (controller.signal.aborted) return
        const denied = error instanceof AuthError && [401, 403].includes(error.status)
        if (denied || !signedIn) {
          history.replaceState(null, '', loginPath)
          setSession(null)
        }
        setMessage(denied
          ? error.status === 401 && !signedIn ? '' : error.message
          : 'Unable to check your session. Check your connection and try again.')
      } finally {
        checking = false
      }
    }
    if (!signedIn) void restore()
    const timer = signedIn ? window.setInterval(restore, 60000) : undefined
    document.addEventListener('visibilitychange', restore)
    return () => {
      controller.abort()
      window.clearInterval(timer)
      document.removeEventListener('visibilitychange', restore)
    }
  }, [signedIn, signingOut, signedOut])

  useEffect(() => {
    function onPageShow(event: PageTransitionEvent) {
      if (event.persisted) location.reload()
    }
    window.addEventListener('pageshow', onPageShow)
    return () => window.removeEventListener('pageshow', onPageShow)
  }, [])

  async function signOut() {
    if (signingOut) return
    setSigningOut(true)
    try {
      await logout(context)
      location.replace(loginPath)
    } catch {
      setMessage('Could not sign out. Check your connection and try again.')
      setSigningOut(false)
    }
  }

  if (session === undefined) {
    return <main className="grid min-h-dvh place-items-center text-muted"><p role="status">Checking your session…</p></main>
  }
  if (!session) {
    return <Login context={context} initialMessage={message} passwordChanged={passwordChanged} onSuccess={current => {
      enterWorkspace()
      setPasswordChanged(false)
      setMessage('')
      setSession(current)
    }} />
  }
  const passwordForm = (
    <ChangePassword context={context} onChanged={() => {
      history.replaceState(null, '', loginPath)
      setMessage('')
      setPasswordChanged(true)
      setSession(null)
    }} />
  )
  const signOutButton = (
    <button className="button w-full disabled:opacity-60" disabled={signingOut} onClick={signOut}>
      {signingOut ? 'Signing out…' : 'Sign out'}
    </button>
  )
  return (
    <>
      {message && <p className="session-alert" role="alert">{message}</p>}
      {session.context === 'org'
        ? <Workspace session={session} signOutButton={signOutButton} passwordForm={passwordForm} />
        : <PlatformShell session={session} signOutButton={signOutButton} passwordForm={passwordForm} />}
    </>
  )
}

export default App
