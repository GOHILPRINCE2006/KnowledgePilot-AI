import { apiRequest } from '../api'
import type { BadgeTone } from '../components/StatusBadge'
import type {
  ApplicationDetail,
  ApplicationList,
  ApplicationRead,
  ApplicationStatus,
  ReviewPayload,
} from './types'

const BASE = '/platform/organization-applications'

export class ApplicationApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function readErrorMessage(response: Response, fallback: string): Promise<string> {
  const body = await response.json().catch(() => null)
  if (typeof body?.detail === 'string' && body.detail.trim()) return body.detail
  return fallback
}

async function handleResponse(response: Response, fallback: string): Promise<Response> {
  if (response.ok) return response
  if (response.status === 401) {
    throw new ApplicationApiError(401, 'Your session has expired. Sign in again.')
  }
  if (response.status === 403) {
    throw new ApplicationApiError(403, 'You do not have permission to perform this action.')
  }
  if (response.status === 404) {
    throw new ApplicationApiError(404, await readErrorMessage(response, 'Application not found.'))
  }
  if (response.status === 409) {
    throw new ApplicationApiError(
      409,
      await readErrorMessage(response, 'This application has already been processed.'),
    )
  }
  if (response.status === 422) {
    throw new ApplicationApiError(422, 'Check the submitted details and try again.')
  }
  throw new ApplicationApiError(response.status, fallback)
}

export async function listApplications(params: {
  status?: ApplicationStatus
  limit: number
  offset: number
  signal?: AbortSignal
}): Promise<ApplicationList> {
  const query = new URLSearchParams({
    limit: String(params.limit),
    offset: String(params.offset),
  })
  if (params.status) query.set('status', params.status)

  const response = await apiRequest(`${BASE}?${query.toString()}`, {
    method: 'GET',
    credentials: 'include',
    signal: params.signal,
  })
  await handleResponse(response, 'Unable to load applications. Please try again.')
  return (await response.json()) as ApplicationList
}

export async function getApplicationDetail(
  id: string,
  signal?: AbortSignal,
): Promise<ApplicationDetail> {
  const response = await apiRequest(`${BASE}/${encodeURIComponent(id)}`, {
    method: 'GET',
    credentials: 'include',
    signal,
  })
  await handleResponse(response, 'Unable to load application details. Please try again.')
  return (await response.json()) as ApplicationDetail
}

export async function decideApplication(
  id: string,
  payload: ReviewPayload,
): Promise<ApplicationRead> {
  const response = await apiRequest(`${BASE}/${encodeURIComponent(id)}/decision`, {
    method: 'PATCH',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  await handleResponse(response, 'Unable to submit review decision. Please try again.')
  return (await response.json()) as ApplicationRead
}

export async function resendActivationEmail(id: string): Promise<{ message: string }> {
  const response = await apiRequest(
    `${BASE}/${encodeURIComponent(id)}/activation-email/resend`,
    {
      method: 'POST',
      credentials: 'include',
    },
  )
  await handleResponse(response, 'Unable to resend activation email. Please try again.')
  return (await response.json()) as { message: string }
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat(undefined, {
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(date)
}

export function formatRoleLabel(role: string | null | undefined): string {
  if (!role) return '—'
  return role
    .split('_')
    .map(part => part.charAt(0) + part.slice(1).toLowerCase())
    .join(' ')
}

export function applicationStatusBadge(status: ApplicationStatus): {
  label: string
  tone: BadgeTone
} {
  if (status === 'APPROVED') return { label: 'Approved', tone: 'approved' }
  if (status === 'REJECTED') return { label: 'Rejected', tone: 'rejected' }
  return { label: 'Pending', tone: 'pending' }
}
