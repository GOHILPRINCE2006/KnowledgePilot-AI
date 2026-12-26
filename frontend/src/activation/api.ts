import { apiRequest } from '../api'

export type ActivationOutcome =
  | { kind: 'success'; message: string }
  | { kind: 'invalid_or_used'; message: string }
  | { kind: 'policy_error'; message: string }
  | { kind: 'denied'; message: string }
  | { kind: 'conflict'; message: string }
  | { kind: 'error'; message: string }

export async function activateOwnerAccount(payload: {
  token: string
  password?: string
}): Promise<ActivationOutcome> {
  const body = payload.password
    ? { token: payload.token, password: payload.password }
    : { token: payload.token }

  let response: Response
  try {
    response = await apiRequest('/owner-activations/activate', {
      method: 'POST',
      credentials: 'omit',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  } catch {
    return {
      kind: 'error',
      message: 'Unable to reach the activation service. Check your connection and try again.',
    }
  }

  const data = await response.json().catch(() => null)

  if (response.ok) {
    return {
      kind: 'success',
      message:
        typeof data?.message === 'string' && data.message.trim()
          ? data.message
          : 'Owner membership activated. Sign in to your workspace.',
    }
  }

  if (response.status === 410) {
    return {
      kind: 'invalid_or_used',
      message:
        typeof data?.detail === 'string' && data.detail.trim()
          ? data.detail
          : 'Activation link is invalid or no longer available.',
    }
  }

  if (response.status === 422) {
    return {
      kind: 'policy_error',
      message:
        typeof data?.detail === 'string' && data.detail.trim()
          ? data.detail
          : 'Please choose a password that meets the security requirements.',
    }
  }

  if (response.status === 403) {
    return {
      kind: 'denied',
      message:
        typeof data?.detail === 'string' && data.detail.trim()
          ? data.detail
          : 'This workspace cannot be activated. Contact platform support.',
    }
  }

  if (response.status === 409) {
    return {
      kind: 'conflict',
      message:
        typeof data?.detail === 'string' && data.detail.trim()
          ? data.detail
          : 'This activation request is no longer eligible. Contact platform support.',
    }
  }

  return {
    kind: 'error',
    message: 'Activation failed due to a server error. Please try again shortly.',
  }
}
