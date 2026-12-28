import { apiRequest } from '../api'
import type { OrgRole } from '../auth/api'
import type { InvitationStatus } from '../org/types'

export type InvitationPreview = {
  organization_name: string
  department_name: string | null
  organization_slug: string
  email: string
  role: OrgRole
  status: InvitationStatus
  expires_at: string
  requires_account_setup: boolean
}

export type InvitationAcceptResult = {
  message: string
  created_new_account: boolean
  organization_slug?: string
}

export class InvitationApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function readDetail(response: Response, fallback: string): Promise<string> {
  const body = await response.json().catch(() => null)
  if (typeof body?.detail === 'string' && body.detail.trim()) return body.detail
  return fallback
}

export async function previewInvitation(
  token: string,
  signal?: AbortSignal,
): Promise<InvitationPreview> {
  const response = await apiRequest('/invitations/preview', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token }),
    referrerPolicy: 'no-referrer',
    credentials: 'omit',
    signal,
  })
  if (response.ok) return (await response.json()) as InvitationPreview
  if (response.status === 404) {
    throw new InvitationApiError(404, 'This invitation link is invalid or was replaced.')
  }
  throw new InvitationApiError(
    response.status,
    await readDetail(response, 'Unable to load invitation details. Please try again.'),
  )
}

export async function acceptInvitation(payload: {
  token: string
  full_name?: string
  password?: string
}): Promise<InvitationAcceptResult> {
  const body: { token: string; full_name?: string; password?: string } = {
    token: payload.token,
  }
  if (payload.full_name) body.full_name = payload.full_name
  if (payload.password) body.password = payload.password

  const response = await apiRequest('/invitations/accept', {
    method: 'POST',
    credentials: 'include',
    referrerPolicy: 'no-referrer',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (response.ok) return (await response.json()) as InvitationAcceptResult
  throw new InvitationApiError(
    response.status,
    await readDetail(response, 'Unable to accept invitation. Please try again.'),
  )
}
