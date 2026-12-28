import { apiRequest } from '../api'
import type { OrgRole } from '../auth/api'
import type { BadgeTone } from '../components/StatusBadge'
import type {
  InvitableRole,
  InvitationListResponse,
  InvitationRead,
  InvitationStatus,
  OrganizationMemberListResponse,
  OrganizationMembershipRead,
} from './types'

// Keep organization labels separate from platform roles with the same wire value.
export const orgRoleLabels: Record<OrgRole, string> = {
  OWNER: 'Owner',
  ADMIN: 'Manager',
  MEMBER: 'Employee',
}

export function canManageOrganization(role: OrgRole): boolean {
  return role === 'OWNER' || role === 'ADMIN'
}

export class OrgApiError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function readDetail(response: Response, fallback: string): Promise<string> {
  const body = await response.json().catch(() => null)
  if (typeof body?.detail === 'string' && body.detail.trim()) return body.detail
  if (response.status === 422 && Array.isArray(body?.detail)) {
    const messages = body.detail.flatMap((issue: { msg?: unknown }) =>
      typeof issue?.msg === 'string' ? [issue.msg] : [],
    )
    if (messages.length) return messages.join(' ')
  }
  return fallback
}

export async function ensureOk(response: Response, fallback: string): Promise<Response> {
  if (response.ok) return response
  if (response.status === 401) {
    throw new OrgApiError(401, 'Your session has expired. Sign in again.')
  }
  if (response.status === 403) {
    throw new OrgApiError(
      403,
      await readDetail(response, 'You do not have permission to perform this action.'),
    )
  }
  if (response.status === 404) {
    throw new OrgApiError(404, await readDetail(response, 'Record not found.'))
  }
  if (response.status === 400 || response.status === 409) {
    throw new OrgApiError(400, await readDetail(response, fallback))
  }
  if (response.status === 422) {
    throw new OrgApiError(422, await readDetail(response, 'Check the entered details and try again.'))
  }
  throw new OrgApiError(response.status, fallback)
}

export async function listMembers(params: {
  role?: OrgRole
  search?: string
  limit: number
  offset: number
  signal?: AbortSignal
}): Promise<OrganizationMemberListResponse> {
  const query = new URLSearchParams({
    limit: String(params.limit),
    offset: String(params.offset),
  })
  if (params.role) query.set('role', params.role)
  if (params.search?.trim()) query.set('search', params.search.trim())

  const response = await apiRequest(`/org/members?${query.toString()}`, {
    method: 'GET',
    credentials: 'include',
    signal: params.signal,
  })
  await ensureOk(response, 'Unable to load organization members.')
  return (await response.json()) as OrganizationMemberListResponse
}

export async function updateMemberRole(
  membershipId: string,
  role: OrgRole,
): Promise<OrganizationMembershipRead> {
  const response = await apiRequest(`/org/members/${encodeURIComponent(membershipId)}`, {
    method: 'PATCH',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ role }),
  })
  await ensureOk(response, 'Unable to update member role.')
  return (await response.json()) as OrganizationMembershipRead
}

export async function removeMember(membershipId: string): Promise<void> {
  const response = await apiRequest(`/org/members/${encodeURIComponent(membershipId)}`, {
    method: 'DELETE',
    credentials: 'include',
  })
  await ensureOk(response, 'Unable to remove member.')
}

export async function listInvitations(params: {
  departmentId?: string
  status?: InvitationStatus
  search?: string
  limit: number
  offset: number
  signal?: AbortSignal
}): Promise<InvitationListResponse> {
  const query = new URLSearchParams({
    limit: String(params.limit),
    offset: String(params.offset),
  })
  if (params.status) query.set('status', params.status)
  if (params.departmentId) query.set('department_id', params.departmentId)
  if (params.search?.trim()) query.set('search', params.search.trim())

  const response = await apiRequest(`/org/invitations?${query.toString()}`, {
    method: 'GET',
    credentials: 'include',
    signal: params.signal,
  })
  await ensureOk(response, 'Unable to load invitations.')
  return (await response.json()) as InvitationListResponse
}

export async function createInvitation(payload: {
  email: string
  role: InvitableRole
  department_id?: string
}): Promise<InvitationRead> {
  const response = await apiRequest('/org/invitations', {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  await ensureOk(response, 'Unable to send invitation.')
  return (await response.json()) as InvitationRead
}

export async function resendInvitation(invitationId: string): Promise<InvitationRead> {
  const response = await apiRequest(
    `/org/invitations/${encodeURIComponent(invitationId)}/resend`,
    {
      method: 'POST',
      credentials: 'include',
    },
  )
  await ensureOk(response, 'Unable to resend invitation.')
  return (await response.json()) as InvitationRead
}

export async function revokeInvitation(invitationId: string): Promise<InvitationRead> {
  const response = await apiRequest(
    `/org/invitations/${encodeURIComponent(invitationId)}/revoke`,
    {
      method: 'POST',
      credentials: 'include',
    },
  )
  await ensureOk(response, 'Unable to revoke invitation.')
  return (await response.json()) as InvitationRead
}

export function getInitials(fullName: string): string {
  const parts = fullName.trim().split(/\s+/).filter(Boolean)
  if (parts.length === 0) return '?'
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase()
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase()
}

export function roleBadgeTone(role: OrgRole): BadgeTone {
  if (role === 'OWNER') return 'pending'
  if (role === 'ADMIN') return 'approved'
  return 'neutral'
}

export function invitationStatusBadge(status: InvitationStatus): {
  label: string
  tone: BadgeTone
} {
  if (status === 'ACCEPTED') return { label: 'Accepted', tone: 'approved' }
  if (status === 'REVOKED') return { label: 'Revoked', tone: 'rejected' }
  if (status === 'EXPIRED') return { label: 'Expired', tone: 'neutral' }
  return { label: 'Pending', tone: 'pending' }
}
