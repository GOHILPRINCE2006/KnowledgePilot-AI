import { useEffect, useMemo, useState } from 'react'
import { activateOwnerAccount } from './api'

const MIN_TOKEN_LENGTH = 20
const MAX_TOKEN_LENGTH = 256
const MIN_PASSWORD_LENGTH = 8
const MAX_PASSWORD_LENGTH = 128
const REDIRECT_SECONDS = 4

export type ActivationPhase =
  | 'invalid_link'
  | 'ready'
  | 'submitting'
  | 'success'
  | 'unavailable'
  | 'denied'

export type PasswordRule = {
  id: string
  label: string
  met: boolean
}

function readTokenFromHash(): string | null {
  const rawHash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  if (!rawHash) return null
  const token = new URLSearchParams(rawHash).get('token')?.trim() ?? ''
  if (token.length < MIN_TOKEN_LENGTH || token.length > MAX_TOKEN_LENGTH) return null
  return token
}

export function useOwnerActivation() {
  // Capture token synchronously on first render so React StrictMode re-mount never loses it.
  const [token] = useState<string | null>(() => readTokenFromHash())
  const [phase, setPhase] = useState<ActivationPhase>(() =>
    token ? 'ready' : 'invalid_link',
  )
  const [existingAccount, setExistingAccount] = useState(false)
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [countdown, setCountdown] = useState(REDIRECT_SECONDS)

  useEffect(() => {
    // Scrub secret bearer fragment from the URL bar after capturing it in memory.
    if (window.location.hash) {
      window.history.replaceState(null, '', window.location.pathname)
    }
  }, [])

  useEffect(() => {
    if (phase !== 'success') return
    const interval = window.setInterval(() => {
      setCountdown(current => {
        if (current <= 1) {
          window.clearInterval(interval)
          window.location.replace('/org/login')
          return 0
        }
        return current - 1
      })
    }, 1000)
    return () => window.clearInterval(interval)
  }, [phase])

  const passwordRules: PasswordRule[] = useMemo(
    () => [
      {
        id: 'length',
        label: `At least ${MIN_PASSWORD_LENGTH} characters`,
        met: password.length >= MIN_PASSWORD_LENGTH && password.length <= MAX_PASSWORD_LENGTH,
      },
      {
        id: 'upper',
        label: 'One uppercase letter',
        met: /[A-Z]/.test(password),
      },
      {
        id: 'number',
        label: 'One number',
        met: /\d/.test(password),
      },
      {
        id: 'special',
        label: 'One special character',
        met: /[^A-Za-z0-9]/.test(password),
      },
    ],
    [password],
  )

  const allRulesMet = passwordRules.every(rule => rule.met)

  async function submit() {
    if (!token || phase === 'submitting') return
    setError('')

    if (!existingAccount) {
      if (!password) {
        setError('Create a password to activate your owner account.')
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
    }

    setPhase('submitting')
    setShowPassword(false)

    const outcome = await activateOwnerAccount({
      token,
      password: existingAccount ? undefined : password,
    })

    if (outcome.kind === 'success') {
      setPassword('')
      setConfirmPassword('')
      setMessage(outcome.message)
      setPhase('success')
      return
    }
    if (outcome.kind === 'invalid_or_used') {
      setMessage(outcome.message)
      setPhase('unavailable')
      return
    }
    if (outcome.kind === 'denied' || outcome.kind === 'conflict') {
      setMessage(outcome.message)
      setPhase('denied')
      return
    }
    setError(outcome.message)
    setPhase('ready')
  }

  return {
    phase,
    existingAccount,
    password,
    confirmPassword,
    showPassword,
    error,
    message,
    countdown,
    passwordRules,
    setExistingAccount: (value: boolean) => {
      setExistingAccount(value)
      setError('')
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
    submit,
  }
}
