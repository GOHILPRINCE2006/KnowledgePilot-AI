import type { OrgRole } from '../auth/api'

export type InvitationStatus = 'PENDING' | 'ACCEPTED' | 'EXPIRED' | 'REVOKED'
export type InvitableRole = 'MEMBER' | 'ADMIN'

export type MemberUserRead = {
  id: string
  full_name: string
  email: string
  platform_role: 'SUPER_ADMIN' | 'ADMIN' | 'NONE'
  is_active: boolean
  is_verified: boolean
  must_change_password: boolean
  created_at: string
  updated_at: string
}

export type OrganizationMembershipRead = {
  has_department_memberships?: boolean | null
  id: string
  organization_id: string
  user_id: string
  role: OrgRole
  invited_by: string | null
  joined_at: string
  is_active: boolean
  updated_at: string
  user: MemberUserRead
}

export type OrganizationMemberListResponse = {
  items: OrganizationMembershipRead[]
  total: number
  limit: number
  offset: number
}

export type InvitationRead = {
  id: string
  organization_id: string
  department_id: string | null
  department_name: string | null
  email: string
  role: OrgRole
  invited_by: string | null
  status: InvitationStatus
  expires_at: string
  accepted_at: string | null
  revoked_at: string | null
  created_at: string
  updated_at: string
}

export type InvitationListResponse = {
  items: InvitationRead[]
  total: number
  limit: number
  offset: number
}

export const ORG_PAGE_SIZE = 50
