import { useEffect, useMemo, useState } from 'react'
import { AuthError, getSession, login } from '../auth/api'
import {
  acceptInvitation,
  InvitationApiError,
  previewInvitation,
  type InvitationPreview,
} from './api'

const MIN_PASSWORD_LENGTH = 8
const MAX_PASSWORD_LENGTH = 128

export type InvitePhase =
  | 'loading'
  | 'invalid'
  | 'expired'
  | 'revoked'
  | 'already_accepted'
  | 'new_user'
  | 'existing_user'
  | 'submitting'
  | 'success'
  | 'error'

export function useInviteAccept(token: string) {
  const [phase, setPhase] = useState<InvitePhase>('loading')
  const [preview, setPreview] = useState<InvitationPreview | null>(null)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [createdNewAccount, setCreatedNewAccount] = useState(false)

  // New user fields
  const [fullName, setFullName] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)

  // Existing user sign-in state
  const [signedInEmail, setSignedInEmail] = useState<string | null>(null)
  const [showSignInForm, setShowSignInForm] = useState(false)
  const [signInPassword, setSignInPassword] = useState('')
  const [signInSlug, setSignInSlug] = useState('')
  const [needsSlug, setNeedsSlug] = useState(false)
  const [reloadTick, setReloadTick] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    async function load() {
      setPhase('loading')
      setError('')
      try {
        const data = await previewInvitation(token, controller.signal)
        if (!active) return
        setPreview(data)
        if (data.status === 'ACCEPTED') {
          setMessage('This invitation has already been accepted.')
          setPhase('already_accepted')
          return
        }
        if (data.status === 'EXPIRED') {
          setMessage('This invitation has expired. Ask an administrator to resend it.')
          setPhase('expired')
          return
        }
        if (data.status === 'REVOKED') {
          setMessage('This invitation has been revoked and can no longer be used.')
          setPhase('revoked')
          return
        }
        if (data.requires_account_setup) {
          setPhase('new_user')
          return
        }

        // For existing users, check whether they are already signed in as the invited email.
        try {
          const session = await getSession('org', controller.signal)
          if (active && session.context === 'org') {
            setSignedInEmail(session.user.email)
          }
        } catch {
          if (active) setSignedInEmail(null)
        }
        if (active) setPhase('existing_user')
      } catch (failure) {
        if (!active || controller.signal.aborted) return
        if (failure instanceof InvitationApiError && failure.status === 404) {
          setMessage(failure.message)
          setPhase('invalid')
          return
        }
        setError(
          failure instanceof InvitationApiError
            ? failure.message
            : 'Unable to load invitation details. Check your connection and try again.',
        )
        setPhase('error')
      }
    }

    void load()
    return () => {
      active = false
      controller.abort()
    }
  }, [token, reloadTick])

  const passwordRules = useMemo(
    () => [
      {
        id: 'length',
        label: `At least ${MIN_PASSWORD_LENGTH} characters`,
        met: password.length >= MIN_PASSWORD_LENGTH && password.length <= MAX_PASSWORD_LENGTH,
      },
      { id: 'upper', label: 'One uppercase letter', met: /[A-Z]/.test(password) },
      { id: 'number', label: 'One number', met: /\d/.test(password) },
      { id: 'special', label: 'One special character', met: /[^A-Za-z0-9]/.test(password) },
    ],
    [password],
  )

  const allRulesMet = passwordRules.every(rule => rule.met)

  function handleAcceptFailure(failure: unknown, fallbackPhase: InvitePhase) {
    if (failure instanceof InvitationApiError) {
      if (failure.status === 404) {
        setMessage(failure.message)
        setPhase('invalid')
        return
      }
      if (failure.status === 409 && failure.message.includes('already been accepted')) {
        setMessage(failure.message)
        setPhase('already_accepted')
        return
      }
      if (failure.status === 410) {
        const lower = failure.message.toLowerCase()
        setMessage(failure.message)
        setPhase(lower.includes('revoked') ? 'revoked' : 'expired')
        return
      }
      setError(failure.message)
      setPhase(fallbackPhase)
      return
    }
    setError('Unable to accept invitation. Check your connection and try again.')
    setPhase(fallbackPhase)
  }

  async function acceptAsNewUser() {
    if (phase !== 'new_user') return
    setError('')
    const trimmedName = fullName.trim()
    if (trimmedName.length < 2) {
      setError('Enter your full name (at least 2 characters).')
      return
    }
    if (!allRulesMet) {
      setError('Your password must meet all listed security requirements.')
      return
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }

    setPhase('submitting')
    setShowPassword(false)
    try {
      const result = await acceptInvitation({
        token,
        full_name: trimmedName,
        password,
      })
      setPassword('')
      setConfirmPassword('')
      setCreatedNewAccount(result.created_new_account)
      setMessage(result.message)
      setPhase('success')
    } catch (failure) {
      handleAcceptFailure(failure, 'new_user')
    }
  }

  async function acceptAsExistingUser() {
    if (phase !== 'existing_user') return
    setError('')
    setPhase('submitting')
    try {
      const result = await acceptInvitation({ token })
      setCreatedNewAccount(result.created_new_account)
      setMessage(result.message)
      setPhase('success')
    } catch (failure) {
      handleAcceptFailure(failure, 'existing_user')
    }
  }

  async function signInAndAccept() {
    if (!preview || phase !== 'existing_user') return
    setError('')
    if (!signInPassword) {
      setError('Enter your account password to sign in.')
      return
    }
    if (needsSlug && signInSlug.trim().length < 2) {
      setError('Enter one of your existing organization slugs to continue.')
      return
    }

    setPhase('submitting')
    setShowPassword(false)
    try {
      const session = await login('org', {
        email: preview.email,
        password: signInPassword,
        organization_slug: needsSlug ? signInSlug.trim() : undefined,
      }).catch(failure => {
        // An existing account without a workspace cannot establish an org
        // session yet. The acceptance endpoint can verify its password directly.
        if (failure instanceof AuthError && failure.status === 403 && !signedInEmail) return null
        throw failure
      })
      setSignInPassword('')
      if (session?.context === 'org') {
        setSignedInEmail(session.user.email)
      }
      const result = await acceptInvitation({ token, password: session ? undefined : signInPassword })
      setCreatedNewAccount(result.created_new_account)
      setMessage(result.message)
      setPhase('success')
    } catch (failure) {
      if (failure instanceof AuthError) {
        if (failure.status === 409) setNeedsSlug(true)
        setError(failure.message)
        setPhase('existing_user')
        return
      }
      handleAcceptFailure(failure, 'existing_user')
    }
  }

  return {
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
    setFullName: (value: string) => {
      setFullName(value)
      if (error) setError('')
    },
    setPassword: (value: string) => {
      setPassword(value)
      if (error) setError('')
    },
    setConfirmPassword: (value: string) => {
      setConfirmPassword(value)
      if (error) setError('')
    },
    toggleShowPassword: () => setShowPassword(current => !current),
    setShowSignInForm: (value: boolean) => {
      setShowSignInForm(value)
      setError('')
    },
    setSignInPassword: (value: string) => {
      setSignInPassword(value)
      if (error) setError('')
    },
    setSignInSlug: (value: string) => {
      setSignInSlug(value)
      if (error) setError('')
    },
    retry: () => setReloadTick(tick => tick + 1),
    acceptAsNewUser,
    acceptAsExistingUser,
    signInAndAccept,
  }
}
