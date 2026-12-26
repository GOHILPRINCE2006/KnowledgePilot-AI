import { useEffect, type FormEvent } from 'react'
import { Brand } from '../Brand'
import { formatDateTime, formatRoleLabel } from '../applications/api'
import { Skeleton } from '../components/Skeleton'
import { StatusBadge } from '../components/StatusBadge'
import { roleBadgeTone } from '../org/api'
import { Icon } from '../workspace/Icon'
import flight from '../auth/flight.svg'
import landscape from '../workspace/landscape.svg'
import type { InvitationPreview } from './api'
import { useInviteAccept } from './useInviteAccept'
import '../auth/login.css'
import '../activation/activation.css'
import '../applications/applications.css'

function InvitationSummary({ preview }: { preview: InvitationPreview }) {
  return (
    <dl className="my-6 grid gap-3 rounded-control border border-line bg-canvas p-4 text-sm sm:grid-cols-2">
      <div>
        <dt className="text-xs font-semibold tracking-wide text-muted uppercase">Organization</dt>
        <dd className="mt-1 font-semibold text-ink">{preview.organization_name}</dd>
      </div>
      <div>
        <dt className="text-xs font-semibold tracking-wide text-muted uppercase">Role</dt>
        <dd className="mt-1">
          <StatusBadge label={formatRoleLabel(preview.role)} tone={roleBadgeTone(preview.role)} />
        </dd>
      </div>
      <div className="sm:col-span-2">
        <dt className="text-xs font-semibold tracking-wide text-muted uppercase">Invited email</dt>
        <dd className="mt-1 wrap-anywhere font-medium text-ink">{preview.email}</dd>
      </div>
      <div className="sm:col-span-2">
        <dt className="text-xs font-semibold tracking-wide text-muted uppercase">Expires</dt>
        <dd className="mt-1 text-muted">{formatDateTime(preview.expires_at)}</dd>
      </div>
    </dl>
  )
}

export function InviteAcceptPage({ token }: { token: string }) {
  const {
    phase,
    preview,
    error,
    message,
    createdNewAccount,
    fullName,
    password,
    confirmPassword,
    showPassword,
    signedInEmail,
    showSignInForm,
    signInPassword,
    signInSlug,
    needsSlug,
    passwordRules,
    setFullName,
    setPassword,
    setConfirmPassword,
    toggleShowPassword,
    setShowSignInForm,
    setSignInPassword,
    setSignInSlug,
    retry,
    acceptAsNewUser,
    acceptAsExistingUser,
    signInAndAccept,
  } = useInviteAccept(token)

  useEffect(() => {
    const title =
      phase === 'success'
        ? 'Invitation accepted'
        : preview
          ? `Join ${preview.organization_name}`
          : 'Organization invitation'
    document.title = `${title} · KnowledgePilot AI`
  }, [phase, preview])

  const busy = phase === 'submitting'
  const matchesSignedIn = Boolean(
    preview && signedInEmail && signedInEmail.toLowerCase() === preview.email.toLowerCase(),
  )
  const showingNewUserForm =
    phase === 'new_user' || (busy && Boolean(preview?.requires_account_setup))
  const showingExistingUserForm =
    phase === 'existing_user' || (busy && preview !== null && !preview.requires_account_setup)

  function onNewUserSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void acceptAsNewUser()
  }

  function onSignInSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void signInAndAccept()
  }

  return (
    <main className="auth-layout">
      <div className="brand flex items-center">
        <img src={landscape} alt="" />
        <a href="/" className="flex items-center gap-2.5">
          <Brand />
        </a>
      </div>

      <section className="auth-content">
        <p className="auth-context">
          <Icon name="invitations" size={18} />
          Organization Invitation
        </p>

        {phase === 'loading' && (
          <div className="grid gap-4" role="status" aria-label="Loading invitation">
            <Skeleton className="h-9 w-64" />
            <Skeleton className="h-4 w-72" />
            <Skeleton className="h-36 w-full rounded-control" />
            <Skeleton className="h-12 w-full rounded-control" />
          </div>
        )}

        {phase === 'error' && (
          <div className="activation-state" role="alert">
            <div className="activation-icon activation-icon-danger">
              <Icon name="alert" size={28} />
            </div>
            <h1>Unable to load invitation</h1>
            <p className="mt-3 text-base text-muted">{error}</p>
            <button type="button" className="button mt-6 w-full" onClick={retry}>
              Try again
            </button>
          </div>
        )}

        {phase === 'invalid' && (
          <div className="activation-state" role="alert">
            <div className="activation-icon activation-icon-danger">
              <Icon name="xCircle" size={28} />
            </div>
            <h1>Invalid invitation link</h1>
            <p className="mt-3 text-base text-muted">
              {message || 'This invitation link is invalid or was replaced.'}
            </p>
            <a href="/org/login" className="button mt-6 w-full">
              Go to workspace sign-in
            </a>
          </div>
        )}

        {(phase === 'expired' || phase === 'revoked') && (
          <div className="activation-state" role="alert">
            <div className="activation-icon activation-icon-danger">
              <Icon name={phase === 'expired' ? 'clock' : 'xCircle'} size={28} />
            </div>
            <h1>{phase === 'expired' ? 'Invitation expired' : 'Invitation revoked'}</h1>
            {preview && <InvitationSummary preview={preview} />}
            <p className="text-base text-muted">{message}</p>
            <a href="/org/login" className="button mt-6 w-full">
              Go to workspace sign-in
            </a>
          </div>
        )}

        {phase === 'already_accepted' && (
          <div className="activation-state" role="status">
            <div className="activation-icon activation-icon-success">
              <Icon name="checkCircle" size={28} />
            </div>
            <h1>Invitation already accepted</h1>
            {preview && <InvitationSummary preview={preview} />}
            <p className="text-base text-muted">{message}</p>
            <a href="/org/login" className="button mt-6 w-full">
              Sign in to your workspace
              <Icon name="arrow" size={17} />
            </a>
          </div>
        )}

        {phase === 'success' && (
          <div className="activation-state" role="status">
            <div className="activation-icon activation-icon-success">
              <Icon name="checkCircle" size={30} />
            </div>
            <h1>Welcome to {preview?.organization_name ?? 'the workspace'}</h1>
            <p className="mt-3 text-base text-muted">
              {createdNewAccount
                ? 'Your account has been created and your membership is now active.'
                : 'Your membership is now active. You can open the workspace with your existing account.'}
            </p>
            {preview && <InvitationSummary preview={preview} />}
            <a href="/org/login" className="button mt-2 w-full">
              Sign in to your workspace
              <Icon name="arrow" size={17} />
            </a>
          </div>
        )}

        {showingNewUserForm && preview && (
          <>
            <h1>You’re invited to join {preview.organization_name}</h1>
            <p className="mt-3 text-base text-muted">
              Set up your account to accept this invitation.
            </p>
            <InvitationSummary preview={preview} />

            <form
              className="grid grid-cols-1 gap-4"
              onSubmit={onNewUserSubmit}
              noValidate
              aria-busy={busy}
            >
              <div>
                <label htmlFor="invite-full-name">Full name</label>
                <div className="auth-field">
                  <Icon name="user" size={18} />
                  <input
                    id="invite-full-name"
                    name="full_name"
                    type="text"
                    autoComplete="name"
                    placeholder="Enter your full name"
                    maxLength={150}
                    value={fullName}
                    disabled={busy}
                    onChange={event => setFullName(event.target.value)}
                  />
                </div>
              </div>

              <div>
                <label htmlFor="invite-password">Password</label>
                <div className="auth-field">
                  <Icon name="lock" size={18} />
                  <input
                    id="invite-password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    placeholder="Create a strong password"
                    maxLength={128}
                    value={password}
                    disabled={busy}
                    onChange={event => setPassword(event.target.value)}
                  />
                  <button
                    type="button"
                    className="icon-button mr-1"
                    disabled={busy}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    onClick={toggleShowPassword}
                  >
                    <Icon name={showPassword ? 'eyeOff' : 'eye'} size={19} />
                  </button>
                </div>
              </div>

              <div>
                <label htmlFor="invite-confirm-password">Confirm password</label>
                <div className="auth-field">
                  <Icon name="lock" size={18} />
                  <input
                    id="invite-confirm-password"
                    name="confirm_password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="new-password"
                    placeholder="Re-enter your password"
                    maxLength={128}
                    value={confirmPassword}
                    disabled={busy}
                    onChange={event => setConfirmPassword(event.target.value)}
                  />
                </div>
              </div>

              <ul className="password-checklist" aria-label="Password requirements">
                {passwordRules.map(rule => (
                  <li key={rule.id} className={rule.met ? 'rule-met' : ''}>
                    <span aria-hidden="true">
                      <Icon name="check" size={13} />
                    </span>
                    {rule.label}
                  </li>
                ))}
              </ul>

              {error && (
                <p className="auth-error" role="alert">
                  {error}
                </p>
              )}

              <button
                type="submit"
                className="button mt-1 h-12 text-[.9375rem] font-semibold disabled:opacity-70"
                disabled={busy}
              >
                {busy ? 'Creating account…' : 'Create account & accept invitation'}
                {!busy && <Icon name="arrow" size={18} />}
              </button>
            </form>
          </>
        )}

        {showingExistingUserForm && preview && (
          <>
            <h1>You’re invited to join {preview.organization_name}</h1>
            <p className="mt-3 text-base text-muted">
              Already have an account? Sign in to accept this invitation with your existing credentials.
            </p>
            <InvitationSummary preview={preview} />

            {matchesSignedIn ? (
              <div className="grid gap-4">
                <p className="rounded-control border border-blue-200 bg-selected px-4 py-3 text-sm text-blue-950">
                  Signed in as <strong>{signedInEmail}</strong>.
                </p>
                {error && (
                  <p className="auth-error" role="alert">
                    {error}
                  </p>
                )}
                <button
                  type="button"
                  className="button h-12 text-[.9375rem] font-semibold disabled:opacity-70"
                  disabled={busy}
                  onClick={() => {
                    void acceptAsExistingUser()
                  }}
                >
                  {busy ? 'Accepting invitation…' : 'Accept invitation'}
                  {!busy && <Icon name="arrow" size={18} />}
                </button>
              </div>
            ) : showSignInForm ? (
              <form
                className="grid grid-cols-1 gap-4"
                onSubmit={onSignInSubmit}
                noValidate
                aria-busy={busy}
              >
                <div>
                  <label htmlFor="existing-email">Account email</label>
                  <div className="auth-field bg-canvas">
                    <Icon name="invitations" size={18} />
                    <input
                      id="existing-email"
                      type="email"
                      value={preview.email}
                      readOnly
                      disabled
                    />
                  </div>
                </div>

                <div>
                  <label htmlFor="existing-password">Password</label>
                  <div className="auth-field">
                    <Icon name="lock" size={18} />
                    <input
                      id="existing-password"
                      type={showPassword ? 'text' : 'password'}
                      autoComplete="current-password"
                      placeholder="Enter your password"
                      maxLength={128}
                      value={signInPassword}
                      disabled={busy}
                      onChange={event => setSignInPassword(event.target.value)}
                    />
                    <button
                      type="button"
                      className="icon-button mr-1"
                      disabled={busy}
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                      onClick={toggleShowPassword}
                    >
                      <Icon name={showPassword ? 'eyeOff' : 'eye'} size={19} />
                    </button>
                  </div>
                </div>

                {needsSlug && (
                  <div>
                    <label htmlFor="existing-slug">Existing organization slug</label>
                    <div className="auth-field">
                      <Icon name="building" size={18} />
                      <input
                        id="existing-slug"
                        type="text"
                        placeholder="your-existing-workspace"
                        value={signInSlug}
                        disabled={busy}
                        onChange={event => setSignInSlug(event.target.value)}
                      />
                    </div>
                  </div>
                )}

                {error && (
                  <p className="auth-error" role="alert">
                    {error}
                  </p>
                )}

                <button
                  type="submit"
                  className="button h-12 text-[.9375rem] font-semibold disabled:opacity-70"
                  disabled={busy}
                >
                  {busy ? 'Signing in & accepting…' : 'Sign in & accept invitation'}
                  {!busy && <Icon name="arrow" size={18} />}
                </button>
                <button
                  type="button"
                  className="button-secondary"
                  disabled={busy}
                  onClick={() => {
                    void acceptAsExistingUser()
                  }}
                >
                  Accept without signing in first
                </button>
              </form>
            ) : (
              <div className="grid gap-3">
                {error && (
                  <p className="auth-error" role="alert">
                    {error}
                  </p>
                )}
                <button
                  type="button"
                  className="button h-12 text-[.9375rem] font-semibold"
                  onClick={() => setShowSignInForm(true)}
                >
                  Sign in to accept invitation
                  <Icon name="arrow" size={18} />
                </button>
                <button
                  type="button"
                  className="button-secondary"
                  disabled={busy}
                  onClick={() => {
                    void acceptAsExistingUser()
                  }}
                >
                  {busy ? 'Accepting invitation…' : 'Accept invitation directly'}
                </button>
              </div>
            )}
          </>
        )}
      </section>

      <div className="auth-art">
        <img src={flight} alt="" />
      </div>
    </main>
  )
}
