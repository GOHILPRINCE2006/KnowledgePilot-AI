import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Icon } from '../workspace/Icon'
import { AuthError, changePassword, passwordRequirements, type Context, type PasswordRequirements } from './api'

const inputs = [
  ['current_password', 'Current password'],
  ['new_password', 'New password'],
  ['confirm_new_password', 'Confirm new password'],
] as const

function PasswordField({ name, label }: { name: string; label: string }) {
  const [visible, setVisible] = useState(false)
  return (
    <div>
      <label htmlFor={name} className="mb-1.5 block font-medium">{label}</label>
      <div className="auth-field">
        <Icon name="lock" size={18} />
        <input id={name} name={name} required
          type={visible ? 'text' : 'password'}
          autoComplete={name === 'current_password' ? 'current-password' : 'new-password'}
          aria-describedby={name === 'current_password' ? undefined : 'requirements'} />
        <button type="button" className="icon-button mr-1"
          aria-label={(visible ? 'Hide ' : 'Show ') + label.toLowerCase()}
          onClick={() => setVisible(!visible)}>
          <Icon name={visible ? 'eyeOff' : 'eye'} size={19} />
        </button>
      </div>
    </div>
  )
}

function requirementsText(policy: PasswordRequirements) {
  const rules = [policy.password_min_length + '–' + policy.password_max_length + ' characters']
  if (policy.require_uppercase) rules.push('an uppercase letter')
  if (policy.require_number) rules.push('a number')
  if (policy.require_special_character) rules.push('a special character')
  return 'Use ' + rules.join(', ') + '. Choose a different password, not a single repeated character.'
}

export function ChangePassword({ context, onChanged }: { context: Context; onChanged: () => void }) {
  const [policy, setPolicy] = useState<PasswordRequirements>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef(false)

  useEffect(() => {
    const controller = new AbortController()
    passwordRequirements(context, controller.signal).then(setPolicy).catch(() => {
      if (!controller.signal.aborted) setError('Could not load password requirements. Refresh the page to retry.')
    })
    return () => controller.abort()
  }, [context])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!policy || pending.current) return
    const form = event.currentTarget
    const data = new FormData(form)
    const current = String(data.get('current_password'))
    const next = String(data.get('new_password'))
    const confirmation = String(data.get('confirm_new_password'))
    if ([current, next, confirmation].some(value => [...value].length > policy.password_max_length)) {
      return setError('Passwords must not exceed ' + policy.password_max_length + ' characters.')
    }
    if (next !== confirmation) return setError('New passwords do not match.')
    if (next === current) return setError('Choose a password different from your current password.')
    if ([...next].length < policy.password_min_length || new Set(next).size < 2 || !next.trim()) {
      return setError('Choose a stronger password that meets the requirements.')
    }
    pending.current = true
    setBusy(true)
    setError('')
    try {
      await changePassword(context, {
        current_password: current, new_password: next, confirm_new_password: confirmation,
      })
      form.reset()
      onChanged()
    } catch (failure) {
      setError(failure instanceof AuthError ? failure.message : 'Unable to confirm the change. Check your connection and sign in again.')
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  return (
    <section className="card max-w-xl p-5 sm:p-7" aria-labelledby="password-title">
      <h2 id="password-title">Change password</h2>
      <p className="mt-2 text-muted">This changes your account password across all workspaces and signs you out on every device.</p>
      <form method="post" className="mt-6 grid gap-5" onSubmit={submit} aria-busy={busy}>
        <fieldset disabled={busy || !policy} className="grid min-w-0 gap-5">
          {inputs.map(([name, label]) => <PasswordField key={name} name={name} label={label} />)}
        </fieldset>
        <p id="requirements" className="text-sm text-muted">
          {policy ? requirementsText(policy) : !error && 'Loading password requirements…'}
        </p>
        {error && <p className="auth-error" role="alert">{error}</p>}
        <button className="button disabled:opacity-60 sm:justify-self-start" disabled={busy || !policy}>
          {busy ? 'Changing password…' : 'Change password'}
        </button>
      </form>
    </section>
  )
}
