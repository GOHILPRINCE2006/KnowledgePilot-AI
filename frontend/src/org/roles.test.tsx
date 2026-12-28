// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { OrgRole } from '../auth/api'
import { InvitationsPage } from './InvitationsPage'
import { MembersPage } from './MembersPage'

// jsdom does not implement native dialog open/close behavior.
HTMLDialogElement.prototype.showModal = function () { this.open = true }
HTMLDialogElement.prototype.close = function () { this.open = false }

const joinedAt = '2026-01-01T00:00:00Z'
const session = (role: OrgRole) => ({
  context: 'org' as const,
  organization: 'Acme',
  organizationId: 'acme',
  membership: { id: 'self', userId: 'self', role, joinedAt },
  user: { full_name: 'Sam Lee', email: 'sam@example.com' },
})

function member(id: string, role: OrgRole) {
  return {
    id, user_id: id, role, joined_at: joinedAt, is_active: true,
    user: { full_name: id, email: id + '@example.com' },
  }
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

it('shows Employees their role without management controls or restricted requests', () => {
  const request = vi.fn()
  vi.stubGlobal('fetch', request)
  render(<MembersPage session={session('MEMBER')} />)
  render(<InvitationsPage session={session('MEMBER')} />)
  expect(screen.getByText('Employee')).toBeTruthy()
  expect(screen.queryByText('Change role')).toBeNull()
  expect(screen.queryByText('Invite Member')).toBeNull()
  expect(screen.queryByRole('combobox')).toBeNull()
  expect(request).not.toHaveBeenCalled()
})

it.each(['OWNER', 'ADMIN'] as const)('%s can invite an Employee with the MEMBER API value', async role => {
  const request = vi.fn(async (_url: string, options: RequestInit) =>
    Response.json(options.method === 'POST' ? JSON.parse(String(options.body)) : { items: [], total: 0 }),
  )
  vi.stubGlobal('fetch', request)
  render(<InvitationsPage session={session(role)} />)
  fireEvent.click((await screen.findAllByText('Invite Member'))[0])
  const select = screen.getByRole('combobox')
  expect(within(select).getByText('Employee').getAttribute('value')).toBe('MEMBER')
  expect(within(select).getByText('Manager').getAttribute('value')).toBe('ADMIN')
  expect(within(select).queryByText('Owner')).toBeNull()
  fireEvent.change(screen.getByLabelText(/Email address/), { target: { value: 'new@example.com' } })
  fireEvent.change(select, { target: { value: 'MEMBER' } })
  fireEvent.click(screen.getByText('Send invitation'))
  expect(await screen.findByText('Invitation sent to new@example.com as Employee.')).toBeTruthy()
  expect(request).toHaveBeenCalledWith('/api/v1/org/invitations', expect.objectContaining({
    method: 'POST', body: JSON.stringify({ email: 'new@example.com', role: 'MEMBER' }),
  }))
})

it('shows role authorization errors in the dialog without changing the badge', async () => {
  vi.stubGlobal('fetch', vi.fn(async (_url: string, options: RequestInit) =>
    options.method === 'PATCH'
      ? Response.json({ detail: 'Only an Owner can change this role.' }, { status: 403 })
      : Response.json({ items: [member('Jo', 'ADMIN')], total: 1 }),
  ))
  render(<MembersPage session={session('ADMIN')} />)
  const table = within(await screen.findByRole('table'))
  fireEvent.click(table.getByText('Change role'))
  fireEvent.change(screen.getByRole('combobox'), { target: { value: 'MEMBER' } })
  fireEvent.click(screen.getByText('Save role'))
  const dialog = within(screen.getByRole('dialog'))
  expect((await dialog.findByRole('alert')).textContent).toBe('Only an Owner can change this role.')
  expect(table.getByText('Manager')).toBeTruthy()
})

it.each(['OWNER', 'ADMIN'] as const)('%s can assign Employee and sees only permitted actions', async role => {
  const items = [member('self', role), member('Alex', 'OWNER'), member('Jo', 'ADMIN')]
  const request = vi.fn(async (_url: string, options: RequestInit) =>
    Response.json(options.method === 'PATCH' ? member('Jo', 'MEMBER') : { items, total: items.length }),
  )
  vi.stubGlobal('fetch', request)
  render(<MembersPage session={session(role)} />)
  const table = within(await screen.findByRole('table'))
  const row = (name: string) => within(table.getByText(name).closest('tr')!)
  expect(row('self').queryByText('Change role')).toBeNull()
  expect(Boolean(row('Alex').queryByText('Change role'))).toBe(role === 'OWNER')
  expect(row('Jo').getByText('Manager')).toBeTruthy()
  fireEvent.click(row('Jo').getByText('Change role'))
  const select = screen.getByRole('combobox')
  expect(Boolean(within(select).queryByText('Owner'))).toBe(role === 'OWNER')
  expect(within(select).getByText('Employee').getAttribute('value')).toBe('MEMBER')
  fireEvent.change(select, { target: { value: 'MEMBER' } })
  fireEvent.click(screen.getByText('Save role'))
  expect(await screen.findByText("Jo's role updated to Employee.")).toBeTruthy()
  expect(row('Jo').getByText('Employee')).toBeTruthy()
  expect(request).toHaveBeenCalledWith('/api/v1/org/members/Jo', expect.objectContaining({
    method: 'PATCH', body: JSON.stringify({ role: 'MEMBER' }),
  }))
})
