import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { Brand } from '../Brand'
import { Icon } from '../workspace/Icon'
import { AuthError, login, type Context, type Session } from './api'
import flight from './flight.svg'
import landscape from '../workspace/landscape.svg'
import './login.css'

function AuthLayout({ children, title }: { children: ReactNode; title: string }) {
  useEffect(() => {
    document.title = title + ' · KnowledgePilot AI'
  }, [title])

  return (
    <main className="auth-layout">
      <div className="brand flex items-center">
        <img src={landscape} alt="" />
        <Brand />
      </div>
      <section className="auth-content">{children}</section>
      <div className="auth-art"><img src={flight} alt="" /></div>
    </main>
  )
}

export function Login({ context, initialMessage, passwordChanged, onSuccess }: {
  context: Context
  initialMessage: string
  passwordChanged?: boolean
  onSuccess: (session: Session) => void
}) {
  const platform = context === 'platform'
  const title = platform ? 'Platform Administration' : 'Organization Workspace'
  const [visible, setVisible] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(initialMessage)
  const [needsSlug, setNeedsSlug] = useState(false)
  const slugInput = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (needsSlug) slugInput.current?.focus()
  }, [needsSlug])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const fields = new FormData(event.currentTarget)
    const password = String(fields.get('password'))
    // Match the API's Unicode character limit without truncating pasted passwords.
    if ([...password].length > 128) {
      setError('Password must not exceed 128 characters.')
      return
    }
    const slug = slugInput.current?.value.trim()
    if (needsSlug && (!slug || slug.length < 2)) {
      setError('Enter your organization slug.')
      slugInput.current?.focus()
      return
    }
    setBusy(true)
    setVisible(false)
    setError('')
    try {
      const current = await login(context, {
        email: String(fields.get('email')).trim(),
        password,
        organization_slug: slug,
      })
      onSuccess(current)
    } catch (failure) {
      if (!platform && failure instanceof AuthError && failure.status === 409) setNeedsSlug(true)
      setError(failure instanceof AuthError ? failure.message : 'Unable to sign in. Check your connection and try again.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <AuthLayout title={title + ' sign-in'}>
      <p className="auth-context"><Icon name={platform ? 'shield' : 'building'} size={18} />{title}</p>
      <h1>{platform ? 'Admin sign-in' : 'Welcome back'}</h1>
      <p className="mt-3 text-base text-muted">
        {platform ? 'Use your platform administrator account to continue.' : 'Sign in to your organization’s workspace.'}
      </p>
      {passwordChanged && (
        <p className="notice-banner notice-success mt-5" role="status">
          Password changed. Sign in again with your new password.
        </p>
      )}
      <form className="mt-8 grid grid-cols-1 gap-5" method="post" onSubmit={submit} aria-busy={busy}>
        <div>
          <label htmlFor="email">Email address</label>
          <div className="auth-field">
            <Icon name="invitations" size={18} />
            <input id="email" name="email" type="email" autoComplete="username" required
              placeholder="you@company.com" disabled={busy}
              onChange={() => { setNeedsSlug(false); setError('') }} />
          </div>
        </div>
        <div>
          <label htmlFor="password">Password</label>
          <div className="auth-field">
            <Icon name="lock" size={18} />
            <input id="password" name="password" type={visible ? 'text' : 'password'}
              placeholder="Enter your password" autoComplete="current-password" required
              disabled={busy} />
            <button type="button" className="icon-button mr-1" disabled={busy}
              aria-label={visible ? 'Hide password' : 'Show password'}
              onClick={() => setVisible(!visible)}><Icon name={visible ? 'eyeOff' : 'eye'} size={19} /></button>
          </div>
        </div>
        {needsSlug && (
          <div>
            <label htmlFor="slug">Organization slug</label>
            <div className="auth-field">
              <Icon name="building" size={18} />
              <input id="slug" ref={slugInput} name="organization_slug" autoCapitalize="none"
                placeholder="your-organization" required minLength={2} maxLength={100} disabled={busy} />
            </div>
          </div>
        )}
        {error && <p className="auth-error" role="alert">{error}</p>}
        <button className="button mt-1 h-12 text-[.9375rem] font-semibold disabled:opacity-70" disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in'}
          {!busy && <Icon name="arrow" size={18} />}
        </button>
      </form>
      {!platform && (
        <p className="mt-4 text-center text-muted">
          New to KnowledgePilot AI? <a className="text-link" href="/company/register">Register your company</a>
        </p>
      )}
      <div className="auth-switch">
        <span>{platform ? 'Workspace member?' : 'Platform administrator?'}</span>
        <a href={platform ? '/org/login' : '/platform/login'} className="text-link">
          {platform ? 'Workspace sign-in' : 'Admin sign-in'}
        </a>
      </div>
    </AuthLayout>
  )
}

export function PlatformHome({ email, signOutButton }: { email: string; signOutButton: ReactNode }) {
  return (
    <AuthLayout title="Platform Administration">
      <p className="auth-context"><Icon name="shield" size={18} />Platform Administration</p>
      <h1>You’re signed in</h1>
      <p className="mt-3 mb-8 wrap-anywhere text-base text-muted">{email}</p>
      {signOutButton}
    </AuthLayout>
  )
}
