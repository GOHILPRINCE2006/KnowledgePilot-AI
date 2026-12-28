// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { OrgRole } from '../auth/api'
import { DepartmentsPage } from './DepartmentsPage'
import { MembersPage } from './MembersPage'

HTMLDialogElement.prototype.showModal = function () { this.open = true }
HTMLDialogElement.prototype.close = function () { this.open = false }

const request = vi.fn()
const session = (role: OrgRole, managedDepartmentId: string | null = null) => ({
  context: 'org' as const, organization: 'Acme', organizationId: 'org',
  user: { full_name: 'Alex', email: 'alex@example.com' },
  membership: { id: 'self', userId: 'alex', role, joinedAt: '2026-01-01', managedDepartmentId },
})
const department = {
  id: 'sales', organization_id: 'org', name: 'Sales', description: 'Customer accounts',
  is_active: true, created_at: '2026-01-01', updated_at: '2026-01-01',
}
const employee = {
  user_id: 'jo', full_name: 'Jo Ray', email: 'jo@example.com', role: 'MEMBER', joined_at: '2026-03-12',
}
const members = '/api/v1/org/departments/sales/members'
const page = (items: unknown[], departmentId = 'sales') => Response.json({
  department_id: departmentId, organization_id: 'org', items, total: items.length, limit: 50, offset: 0,
})

beforeEach(() => { vi.stubGlobal('fetch', request) })
afterEach(() => { cleanup(); request.mockReset(); vi.unstubAllGlobals() })

async function openDetails(role: OrgRole, assignment: string | null, active = true) {
  const item = { ...department, is_active: active }
  request.mockResolvedValueOnce(page([item])).mockResolvedValueOnce(Response.json(item))
    .mockResolvedValueOnce(page([]))
  if (role === 'ADMIN' && assignment === item.id && active) request.mockResolvedValueOnce(page([]))
  const view = render(<DepartmentsPage session={session(role, assignment)} />)
  fireEvent.click(await screen.findByText('Sales'))
  await screen.findByText('No managers assigned.')
  return view
}

function click(label: string) {
  fireEvent.click(screen.getByRole('button', { name: label }))
}

function confirmRemoval() {
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remove from Department' }))
}

it.each(['ADMIN', 'OWNER'] as const)('%s can confirm removal and see the refreshed roster', async role => {
  await openDetails(role, role === 'ADMIN' ? 'sales' : null)
  request.mockResolvedValueOnce(page([employee]))
    .mockResolvedValueOnce(new Response(null, { status: 204 })).mockResolvedValueOnce(page([]))
  click('Employees')
  expect(screen.getByText(/Loading employees/)).toBeTruthy()
  expect(await screen.findByText('Jo Ray')).toBeTruthy()
  expect(screen.getByText('jo@example.com')).toBeTruthy()
  expect(screen.getByText('Employee')).toBeTruthy()
  expect(screen.getByText(/Joined department/)).toBeTruthy()
  click('Remove from Department')
  expect(screen.getByRole('dialog').textContent).toContain('other department memberships will stay intact')
  click('Cancel')
  expect(request.mock.calls.some(([, options]) => options.method === 'DELETE')).toBe(false)
  click('Remove from Department')
  confirmRemoval()
  expect(await screen.findByText('Jo Ray was removed from Sales.')).toBeTruthy()
  expect(await screen.findByText('No employees in this department.')).toBeTruthy()
  expect(request).toHaveBeenCalledWith(members + '/jo', expect.objectContaining({
    credentials: 'include', method: 'DELETE',
  }))
  expect(request).toHaveBeenLastCalledWith(members + '?limit=50&offset=0', expect.anything())
  expect(screen.queryByText(employee.email)).toBeNull()
})

it('rejects mismatched responses and keeps the employee visible after a failed removal', async () => {
  await openDetails('OWNER', null)
  request.mockResolvedValueOnce(page([employee], 'other')).mockResolvedValueOnce(page([employee]))
    .mockResolvedValueOnce(Response.json({ detail: 'Department access denied.' }, { status: 403 }))
  click('Employees')
  expect((await screen.findByRole('alert')).textContent).toMatch(/workspace has changed/)
  expect(screen.queryByText(employee.email)).toBeNull()
  click('Retry')
  await screen.findByText(employee.email)
  click('Remove from Department')
  confirmRemoval()
  expect(await within(screen.getByRole('dialog')).findByRole('alert')).toBeTruthy()
  expect(screen.getByText('Department access denied.')).toBeTruthy()
  click('Cancel')
  expect(screen.getByText(employee.email)).toBeTruthy()
})

it.each([
  ['MEMBER', null, true], ['ADMIN', 'other', true], ['ADMIN', null, true], ['ADMIN', 'sales', false],
] as const)('hides the roster for %s assigned to %s with active=%s', async (role, assignment, active) => {
  await openDetails(role, assignment, active)
  expect(screen.queryByRole('button', { name: 'Employees' })).toBeNull()
  expect(screen.queryByText('Remove from Department')).toBeNull()
  expect(request).toHaveBeenCalledTimes(3)
})

it('discards private data when the manager assignment changes', async () => {
  const view = await openDetails('ADMIN', 'sales')
  request.mockResolvedValueOnce(page([employee])).mockResolvedValueOnce(page([department]))
  click('Employees')
  await screen.findByText(employee.email)
  click('Remove from Department')
  view.rerender(<DepartmentsPage session={session('ADMIN', 'research')} />)
  await screen.findByText('Sales')
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(screen.queryByText(employee.email)).toBeNull()
})

it('does not offer cascading organization removal to a Manager for a linked employee', async () => {
  request.mockResolvedValueOnce(page([{
    ...employee, id: 'membership', user: employee, has_department_memberships: true,
  }]))
  render(<MembersPage session={session('ADMIN', 'sales')} />)
  await screen.findByRole('table')
  expect(screen.queryByRole('button', { name: /Remove/ })).toBeNull()
})
