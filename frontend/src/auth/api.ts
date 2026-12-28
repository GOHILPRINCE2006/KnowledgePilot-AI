import { apiRequest } from '../api'

export type Context = 'org' | 'platform'
export type OrgRole = 'OWNER' | 'ADMIN' | 'MEMBER'
export type Credentials = { email: string; password: string; organization_slug?: string }

// Only retain the fields displayed by the shell. The backend authorizes every request.
type User = { full_name: string; email: string }
export type OrgMembershipInfo = {
  id: string
  managedDepartmentId?: string | null
  userId: string
  role: OrgRole
  joinedAt: string
}
export type Session =
  | { context: 'platform'; user: User; role?: string }
  | { context: 'org'; user: User; organization: string; organizationId: string; membership: OrgMembershipInfo }

const endpoints = { platform: '/auth', org: '/org/auth' }

export class AuthError extends Error {
  readonly status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

type Action = 'login' | 'me' | 'logout'

async function request(context: Context, action: Action, options: RequestInit = {}) {
  const response = await apiRequest(endpoints[context] + '/' + action, {
    ...options,
    credentials: 'include',
    method: action === 'me' ? 'GET' : 'POST',
  })
  if (response.ok) return response

  // Never render arbitrary error bodies: validation details can include submitted values.
  const status = response.status
  if (status === 401) {
    const invalid = 'Check your email and password' + (context === 'org' ? ' or your workspace access.' : '.')
    throw new AuthError(status, action === 'login' ? invalid : 'Your session has expired. Sign in again.')
  }
  if (status === 403) {
    const body = await response.json().catch(() => null)
    const denied = context === 'org'
      ? 'You don’t have active access to this workspace. Contact your organization administrator.'
      : 'This account does not have platform administrator access.'
    throw new AuthError(status, ['Account is deactivated', 'Account is deactivated.'].includes(body?.detail)
      ? 'Your account is inactive. Contact your administrator.' : denied)
  }
  if (status === 409 && context === 'org' && action === 'login') {
    throw new AuthError(status, 'You belong to multiple organizations. Enter the slug of the workspace you want to open.')
  }
  if (status === 422) throw new AuthError(status, 'Check the information you entered and try again.')
  throw new AuthError(status, 'The sign-in service is unavailable. Please try again shortly.')
}

function readUser(value: unknown): User {
  if (!value || typeof value !== 'object' ||
      !('full_name' in value) || typeof value.full_name !== 'string' ||
      !('email' in value) || typeof value.email !== 'string') {
    throw new Error('Unexpected session response')
  }
  return { full_name: value.full_name, email: value.email }
}

function readOrgRole(value: unknown): OrgRole {
  if (value === 'OWNER' || value === 'ADMIN' || value === 'MEMBER') return value
  throw new Error('Unexpected workspace role')
}

export async function getSession(context: Context, signal?: AbortSignal): Promise<Session> {
  const response = await request(context, 'me', { signal })
  const data = await response.json()
  if (context === 'platform') {
    const role = typeof data?.platform_role === 'string' ? data.platform_role : undefined
    return { context, user: readUser(data), role }
  }
  if (
    typeof data?.organization?.name !== 'string' ||
    typeof data.organization.id !== 'string' ||
    !data.membership ||
    typeof data.membership.id !== 'string' ||
    typeof data.user?.id !== 'string' ||
    typeof data.membership.joined_at !== 'string'
  ) {
    throw new Error('Unexpected workspace session')
  }
  return {
    context,
    user: readUser(data.user),
    organization: data.organization.name,
    organizationId: data.organization.id,
    membership: {
      id: data.membership.id,
      managedDepartmentId: data.membership.managed_department_id ?? null,
      userId: data.user.id,
      role: readOrgRole(data.membership.role),
      joinedAt: data.membership.joined_at,
    },
  }
}

export async function login(context: Context, credentials: Credentials) {
  const { email, password, organization_slug } = credentials
  const payload = context === 'org' && organization_slug ? { email, password, organization_slug } : { email, password }
  await request(context, 'login', {
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  // A 200 login alone doesn't establish that the browser accepted the cookie.
  try {
    return await getSession(context)
  } catch (error) {
    if (error instanceof AuthError && error.status === 401) {
      throw new AuthError(401, 'Could not confirm your session. Allow cookies for this site and try again.')
    }
    throw error
  }
}

export async function logout(context: Context) {
  await request(context, 'logout')
}

export type PasswordRequirements = {
  password_min_length: number
  password_max_length: number
  require_uppercase: boolean
  require_number: boolean
  require_special_character: boolean
}

export async function passwordRequirements(context: Context, signal: AbortSignal): Promise<PasswordRequirements> {
  const response = await apiRequest(endpoints[context] + '/password-requirements', {
    credentials: 'include', signal,
  })
  if (!response.ok) throw new AuthError(response.status, 'Unable to load password requirements.')
  return response.json()
}

export async function changePassword(context: Context, fields: {
  current_password: string
  new_password: string
  confirm_new_password: string
}) {
  const response = await apiRequest(endpoints[context] + '/change-password', {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', 'X-KP-Password-Change': '1' },
    body: JSON.stringify(fields),
  })
  if (response.ok) return
  // Never display server-provided validation input or arbitrary exception text.
  const messages: Record<number, string> = {
    400: 'Could not verify your current password. Check it and try again.',
    401: 'Your session has expired. Sign in again.',
    403: 'Password change was denied. Refresh the page and try again.',
    422: 'Check the password requirements and confirmation, then try again.',
  }
  throw new AuthError(response.status, messages[response.status] ?? 'Unable to change password. Try again later.')
}
