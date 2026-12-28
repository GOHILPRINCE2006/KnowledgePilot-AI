import { apiRequest } from '../api'
import { AuthError, getSession } from '../auth/api'
import { ensureOk, OrgApiError } from './api'
import { ORG_PAGE_SIZE } from './types'
import type { OrgRole } from '../auth/api'

export type Department = {
  id: string
  organization_id: string
  name: string
  description: string | null
  is_active: boolean
  created_at: string
  updated_at: string
}

export type DepartmentList = {
  items: Department[]
  total: number
  limit: number
  offset: number
}

export type DepartmentFields = Pick<Department, 'name' | 'description'>

const path = '/org/departments'
const changedWorkspace = 'Your workspace has changed. Refresh the page to continue.'

function checkDepartment(item: Department, organizationId: string, id?: string) {
  if (item.organization_id !== organizationId || (id && item.id !== id)) {
    throw new OrgApiError(403, changedWorkspace)
  }
  return item
}

export async function listDepartments(organizationId: string, offset: number, signal: AbortSignal) {
  const response = await apiRequest(`${path}?limit=${ORG_PAGE_SIZE}&offset=${offset}`, {
    credentials: 'include', signal,
  })
  await ensureOk(response, 'Unable to load departments.')
  const page: DepartmentList = await response.json()
  for (const item of page.items) checkDepartment(item, organizationId)
  return page
}

export async function getDepartment(organizationId: string, id: string, signal: AbortSignal) {
  const response = await apiRequest(path + '/' + encodeURIComponent(id), { credentials: 'include', signal })
  await ensureOk(response, 'Unable to load department details.')
  return checkDepartment(await response.json(), organizationId, id)
}

export async function saveDepartment(organizationId: string, fields: DepartmentFields, id?: string) {
  // Unlike PATCH, POST has no resource ID to scope it if another tab switched accounts.
  if (!id) {
    const current = await getSession('org')
    if (current.context !== 'org' || current.organizationId !== organizationId || current.membership.role !== 'OWNER') {
      throw new OrgApiError(403, changedWorkspace)
    }
  }
  const response = await apiRequest(id ? path + '/' + encodeURIComponent(id) : path, {
    method: id ? 'PATCH' : 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(fields),
  })
  await ensureOk(response, 'Unable to save the department.')
  return checkDepartment(await response.json(), organizationId, id)
}

export async function deactivateDepartment(organizationId: string, id: string) {
  const response = await apiRequest(`${path}/${encodeURIComponent(id)}/deactivate`, {
    method: 'PATCH', credentials: 'include',
  })
  await ensureOk(response, 'Unable to deactivate the department.')
  return checkDepartment(await response.json(), organizationId, id)
}

export function departmentError(error: unknown) {
  return error instanceof OrgApiError || error instanceof AuthError
    ? error.message
    : 'Request failed. Check your connection and try again.'
}

export type DepartmentManager = {
  membership_id: string
  full_name: string
  email: string | null
}

export type DepartmentMember = {
  user_id: string
  full_name: string
  email: string
  role: OrgRole
  joined_at: string
}

export type DepartmentMemberPage = {
  organization_id: string
  department_id: string
  items: DepartmentMember[]
  total: number
  limit: number
  offset: number
}

function membersPath(department: Department) {
  return path + '/' + encodeURIComponent(department.id) + '/members'
}

export async function listDepartmentMembers(department: Department, offset: number, signal: AbortSignal) {
  const response = await apiRequest(`${membersPath(department)}?limit=${ORG_PAGE_SIZE}&offset=${offset}`, {
    credentials: 'include', signal,
  })
  await ensureOk(response, 'Unable to load department employees.')
  const page: DepartmentMemberPage = await response.json()
  if (page.organization_id !== department.organization_id || page.department_id !== department.id) {
    throw new OrgApiError(403, changedWorkspace)
  }
  return page
}

export async function removeDepartmentEmployee(department: Department, userId: string) {
  const response = await apiRequest(membersPath(department) + '/' + encodeURIComponent(userId), {
    method: 'DELETE', credentials: 'include',
  })
  await ensureOk(response, 'Unable to remove the employee from this department.')
}

function managersPath(department: Department) {
  return path + '/' + encodeURIComponent(department.id) + '/managers'
}

async function readManagers(response: Response, department: Department) {
  const data: { organization_id: string; department_id: string; items: DepartmentManager[] } = await response.json()
  if (data.organization_id !== department.organization_id || data.department_id !== department.id) {
    throw new OrgApiError(403, changedWorkspace)
  }
  return data.items
}

export async function listDepartmentManagers(department: Department, signal: AbortSignal, available = false) {
  const response = await apiRequest(managersPath(department) + (available ? '/available' : ''), {
    credentials: 'include', signal,
  })
  await ensureOk(response, 'Unable to load department managers.')
  return readManagers(response, department)
}

export async function assignDepartmentManagers(department: Department, ids: string[]) {
  const response = await apiRequest(managersPath(department), {
    method: 'POST', credentials: 'include', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ membership_ids: ids }),
  })
  await ensureOk(response, 'Unable to assign managers.')
  return readManagers(response, department)
}

export async function removeDepartmentManager(department: Department, membershipId: string) {
  const response = await apiRequest(managersPath(department) + '/' + encodeURIComponent(membershipId), {
    method: 'DELETE', credentials: 'include',
  })
  await ensureOk(response, 'Unable to remove the manager.')
}
