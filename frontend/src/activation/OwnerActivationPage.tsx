import { useEffect, type FormEvent } from 'react'
import { Brand } from '../Brand'
import { Icon } from '../workspace/Icon'
import flight from '../auth/flight.svg'
import landscape from '../workspace/landscape.svg'
import '../auth/login.css'
import './activation.css'
import '../applications/applications.css'
import { useOwnerActivation } from './useOwnerActivation'

export function OwnerActivationPage() {
  const {
    phase,
    existingAccount,
    password,
    confirmPassword,
    showPassword,
    error,
    message,
    countdown,
    passwordRules,
    setExistingAccount,
    setPassword,
    setConfirmPassword,
    toggleShowPassword,
    submit,
  } = useOwnerActivation()

  useEffect(() => {
    const title =
      phase === 'success'
        ? 'Workspace activated'
        : phase === 'invalid_link' || phase === 'unavailable'
          ? 'Activation link unavailable'
          : 'Activate your workspace'
    document.title = `${title} · KnowledgePilot AI`
  }, [phase])

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void submit()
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
          <Icon name="building" size={18} />
          Owner Activation
        </p>

        {phase === 'invalid_link' && (
          <div className="activation-state">
            <div className="activation-icon activation-icon-danger">
              <Icon name="xCircle" size={28} />
            </div>
            <h1>Invalid activation link</h1>
            <p className="mt-3 text-base text-muted">
              This link is missing a valid activation token. Open the latest activation email sent to your inbox, or ask a platform administrator to resend it.
            </p>
            <div className="mt-7 flex flex-col gap-3 sm:flex-row">
              <a href="/org/login" className="button flex-1">
                Go to workspace sign-in
              </a>
              <a href="/company/register" className="button-secondary flex-1">
                Register company
              </a>
            </div>
          </div>
        )}

        {phase === 'unavailable' && (
          <div className="activation-state" role="alert">
            <div className="activation-icon activation-icon-danger">
              <Icon name="clock" size={28} />
            </div>
            <h1>Link expired or already used</h1>
            <p className="mt-3 text-base text-muted">
              {message || 'This activation link is invalid or no longer available.'}
            </p>
            <ul className="activation-reasons">
              <li>The link has already been used to activate your workspace.</li>
              <li>The single-use link expired or was replaced by a newer email.</li>
              <li>The link was copied incompletely from your email client.</li>
            </ul>
            <p className="mt-5 text-sm text-muted">
              If your workspace is already active, sign in below. Otherwise, ask a platform administrator to resend your activation email.
            </p>
            <a href="/org/login" className="button mt-6 w-full">
              Go to workspace sign-in
              <Icon name="arrow" size={17} />
            </a>
          </div>
        )}

        {phase === 'denied' && (
          <div className="activation-state" role="alert">
            <div className="activation-icon activation-icon-danger">
              <Icon name="alert" size={28} />
            </div>
            <h1>Activation unavailable</h1>
            <p className="mt-3 text-base text-muted">{message}</p>
            <a href="/org/login" className="button mt-7 w-full">
              Back to workspace sign-in
            </a>
          </div>
        )}

        {phase === 'success' && (
          <div className="activation-state" role="status">
            <div className="activation-icon activation-icon-success">
              <Icon name="checkCircle" size={30} />
            </div>
            <h1>Workspace activated</h1>
            <p className="mt-3 text-base text-muted">{message}</p>
            <p className="mt-5 rounded-control border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
              Redirecting you to Organization sign-in in <strong>{countdown}</strong>s…
            </p>
            <a href="/org/login" className="button mt-6 w-full">
              Sign in to your workspace now
              <Icon name="arrow" size={17} />
            </a>
          </div>
        )}

        {(phase === 'ready' || phase === 'submitting') && (
          <>
            <h1>Activate your workspace</h1>
            <p className="mt-3 text-base text-muted">
              {existingAccount
                ? 'Confirm activation to link this new workspace to your existing KnowledgePilot AI account.'
                : 'Set a strong password to complete setup and activate your owner account.'}
            </p>

            <form
              className="mt-7 grid grid-cols-1 gap-5"
              onSubmit={onSubmit}
              noValidate
              aria-busy={phase === 'submitting'}
            >
              <label className="activation-toggle">
                <input
                  type="checkbox"
                  checked={existingAccount}
                  disabled={phase === 'submitting'}
                  onChange={event => setExistingAccount(event.target.checked)}
                />
                <span>I already have a KnowledgePilot AI account</span>
              </label>

              {!existingAccount && (
                <>
                  <div>
                    <label htmlFor="activation-password">New password</label>
                    <div className="auth-field">
                      <Icon name="lock" size={18} />
                      <input
                        id="activation-password"
                        name="password"
                        type={showPassword ? 'text' : 'password'}
                        autoComplete="new-password"
                        placeholder="Create a strong password"
                        maxLength={128}
                        value={password}
                        disabled={phase === 'submitting'}
                        onChange={event => setPassword(event.target.value)}
                      />
                      <button
                        type="button"
                        className="icon-button mr-1"
                        disabled={phase === 'submitting'}
                        aria-label={showPassword ? 'Hide password' : 'Show password'}
                        onClick={toggleShowPassword}
                      >
                        <Icon name={showPassword ? 'eyeOff' : 'eye'} size={19} />
                      </button>
                    </div>
                  </div>

                  <div>
                    <label htmlFor="activation-confirm">Confirm password</label>
                    <div className="auth-field">
                      <Icon name="lock" size={18} />
                      <input
                        id="activation-confirm"
                        name="confirm_password"
                        type={showPassword ? 'text' : 'password'}
                        autoComplete="new-password"
                        placeholder="Re-enter your password"
                        maxLength={128}
                        value={confirmPassword}
                        disabled={phase === 'submitting'}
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
                </>
              )}

              {error && (
                <p className="auth-error" role="alert">
                  {error}
                </p>
              )}

              <button
                type="submit"
                className="button mt-1 h-12 text-[.9375rem] font-semibold disabled:opacity-70"
                disabled={phase === 'submitting'}
              >
                {phase === 'submitting'
                  ? 'Activating workspace…'
                  : existingAccount
                    ? 'Activate workspace'
                    : 'Set password & activate'}
                {phase !== 'submitting' && <Icon name="arrow" size={18} />}
              </button>
            </form>

            <div className="auth-switch">
              <span>Already activated?</span>
              <a href="/org/login" className="text-link">
                Workspace sign-in
              </a>
            </div>
          </>
        )}
      </section>

      <div className="auth-art">
        <img src={flight} alt="" />
      </div>
    </main>
  )
}
