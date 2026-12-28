// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { InviteAcceptPage } from '../invitations/InviteAcceptPage'
import { DepartmentsPage } from './DepartmentsPage'
import { InvitationsPage } from './InvitationsPage'
import type { OrgRole } from '../auth/api'

HTMLDialogElement.prototype.showModal = function () { this.open = true }
HTMLDialogElement.prototype.close = function () { this.open = false }

const request = vi.fn()
const email = 'hire@example.com'
const session = (role: OrgRole, managedDepartmentId: string | null = 'sales') => ({
  context: 'org' as const, organization: 'Acme', organizationId: 'org',
  membership: { id: 'm', userId: 'u', role, joinedAt: '2026-01-01', managedDepartmentId },
  user: { full_name: 'Alex Lee', email: 'alex@example.com' },
})
const sales = {
  id: 'sales', name: 'Sales', organization_id: 'org', is_active: true,
  description: null, created_at: '2026-01-01', updated_at: '2026-01-01',
}
const pending = {
  id: 'invite', email, role: 'MEMBER', organization_id: 'org', department_id: 'sales',
  status: 'PENDING', expires_at: '2027-01-01',
}
const page = (items: unknown[]) => Response.json({ items, total: items.length, limit: 50, offset: 0 })
const roster = () => Response.json({ department_id: 'sales', organization_id: 'org', items: [] })

beforeEach(() => { vi.stubGlobal('fetch', request) })
afterEach(() => { cleanup(); vi.unstubAllGlobals(); request.mockReset() })

async function openSales(role: OrgRole, assigned: string | null, active = true) {
  const item = { ...sales, is_active: active }
  request.mockResolvedValueOnce(page([item])).mockResolvedValueOnce(Response.json(item))
    .mockResolvedValueOnce(roster()).mockResolvedValueOnce(page([]))
  render(<DepartmentsPage session={session(role, assigned)} />)
  fireEvent.click(await screen.findByText('Sales'))
  await screen.findByText('No managers assigned.')
}

it('invites only Employees, handles backend validation and refreshes pending invitations', async () => {
  await openSales('ADMIN', 'sales')
  await screen.findByText('No pending invitations.')
  expect(request).toHaveBeenCalledWith(expect.stringContaining('department_id=sales'), expect.anything())
  request.mockResolvedValueOnce(Response.json({ detail: [{ msg: 'Invalid email address.' }] }, { status: 422 }))
    .mockResolvedValueOnce(Response.json(pending, { status: 201 })).mockResolvedValueOnce(page([pending]))
  fireEvent.click(screen.getByRole('button', { name: 'Invite Employee' }))
  const form = within(screen.getByRole('dialog'))
  expect(form.queryByRole('combobox')).toBeNull()
  fireEvent.change(form.getByLabelText(/Email address/), { target: { value: email } })
  fireEvent.click(form.getByText('Send invitation'))
  expect(await form.findByText('Invalid email address.')).toBeTruthy()
  fireEvent.click(form.getByText('Send invitation'))
  expect(await screen.findByText('Invitation sent to hire@example.com as Employee.')).toBeTruthy()
  expect(await screen.findByText(email)).toBeTruthy()
  expect(request).toHaveBeenCalledWith('/api/v1/org/invitations', expect.objectContaining({
    method: 'POST', credentials: 'include', body: JSON.stringify({ email, role: 'MEMBER', department_id: 'sales' }),
  }))
})

it.each([
  ['ADMIN', 'research', true], ['ADMIN', null, true], ['MEMBER', null, true], ['ADMIN', 'sales', false],
] as const)('hides employee invitations for %s assigned to %s, active=%s', async (role, assigned, active) => {
  await openSales(role, assigned, active)
  expect(screen.queryByText('Invite Employee')).toBeNull()
  expect(request).toHaveBeenCalledTimes(3)
})

it('distinguishes invitations to different departments for the same email on the Owner page', async () => {
  request.mockResolvedValueOnce(page([
    { ...pending, department_name: 'Sales' },
    { ...pending, id: 'other', department_id: 'research', department_name: 'Research' },
  ])).mockResolvedValueOnce(page([]))
  render(<InvitationsPage session={session('OWNER', null)} />)
  const table = within(await screen.findByRole('table'))
  expect(table.getAllByText(email)).toHaveLength(2)
  expect(table.getByText('Sales')).toBeTruthy()
  expect(table.getByText('Research')).toBeTruthy()
})

it('does not expose the organization role picker to a Manager', async () => {
  request.mockResolvedValueOnce(page([])).mockResolvedValueOnce(page([]))
  render(<InvitationsPage session={session('ADMIN')} />)
  await screen.findByText('No invitations found')
  expect(screen.queryByText('Invite Member')).toBeNull()
  expect(screen.queryByRole('combobox')).toBeNull()
})

it('identifies the department and sends the existing recipient session on acceptance', async () => {
  const token = 'test-department-invitation-token'
  request.mockResolvedValueOnce(Response.json({
    ...pending, organization_name: 'Acme', department_name: 'Sales', requires_account_setup: false,
  })).mockResolvedValueOnce(Response.json({
    organization: { name: 'Acme', id: 'org' }, user: { id: 'hire', full_name: 'New Hire', email },
    membership: { id: 'emp', role: 'MEMBER', joined_at: '2026-01-01' },
  })).mockResolvedValueOnce(Response.json({ message: 'Accepted', created_new_account: false }))
  render(<InviteAcceptPage token={token} />)
  expect(await screen.findByText('Sales')).toBeTruthy()
  expect(screen.getByText('Acme')).toBeTruthy()
  fireEvent.click(await screen.findByRole('button', { name: 'Accept invitation' }))
  expect(await screen.findByText('You joined Sales as an Employee.')).toBeTruthy()
  expect(request).toHaveBeenLastCalledWith('/api/v1/invitations/accept', expect.objectContaining({
    method: 'POST', credentials: 'include', body: JSON.stringify({ token }),
  }))
})
