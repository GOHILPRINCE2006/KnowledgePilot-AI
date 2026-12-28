// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { OrgRole } from '../auth/api'
import { App } from '../App'
import { DepartmentsPage } from './DepartmentsPage'

HTMLDialogElement.prototype.showModal = function () { this.open = true }
HTMLDialogElement.prototype.close = function () { this.open = false }

const date = '2026-01-01T00:00:00Z'
const root = '/api/v1/org/departments'
const session = (role: OrgRole = 'OWNER', organizationId = 'alpha') => ({
  context: 'org' as const, organization: 'Acme', organizationId,
  user: { full_name: 'Sam Lee', email: 'sam@example.com' },
  membership: { id: 'membership', userId: 'sam', role, joinedAt: date },
})
const me = (id = 'alpha') => Response.json({
  user: { ...session().user, id: 'sam' }, organization: { name: 'Acme', id },
  membership: { id: 'membership', role: 'OWNER', joined_at: date },
})
const sales = {
  id: 'sales', organization_id: 'alpha', name: 'Sales', description: 'Client accounts',
  is_active: true, created_at: date, updated_at: date,
}
const page = (...items: typeof sales[]) => Response.json({ items, total: items.length, limit: 50, offset: 0 })
const request = vi.fn()
const click = (name: string) => fireEvent.click(screen.getByRole('button', { name }))
const dialog = () => within(screen.getByRole('dialog'))
const confirm = (name: string) => fireEvent.click(dialog().getByRole('button', { name }))

beforeEach(() => { vi.stubGlobal('fetch', request) })
afterEach(() => {
  cleanup()
  request.mockReset()
  vi.unstubAllGlobals()
  history.replaceState(null, '', '/')
})

it('opens Departments from workspace navigation using the current session', async () => {
  history.replaceState(null, '', '/org/overview')
  vi.stubGlobal('matchMedia', () => ({ addEventListener: vi.fn(), removeEventListener: vi.fn() }))
  vi.stubGlobal('scrollTo', vi.fn())
  request.mockResolvedValueOnce(me()).mockResolvedValueOnce(page(sales))
  render(<App />)
  const link = await screen.findByRole('link', { name: 'Departments' })
  fireEvent.click(link)
  expect(await screen.findByText('Sales')).toBeTruthy()
  expect(location.pathname).toBe('/org/departments')
  expect(link.getAttribute('aria-current')).toBe('page')
})

it('never renders mismatched department details or their actions', async () => {
  request.mockResolvedValueOnce(page(sales)).mockResolvedValueOnce(Response.json({
    ...sales, organization_id: 'beta', description: 'Other organization',
  }))
  render(<DepartmentsPage session={session()} />)
  fireEvent.click(await screen.findByText('Sales'))
  expect((await screen.findByRole('alert')).textContent).toMatch(/workspace has changed/)
  expect(screen.queryByText('Other organization')).toBeNull()
  expect(screen.queryByText('Edit department')).toBeNull()
})

it('loads, handles errors, retries and paginates active and inactive departments', async () => {
  request.mockResolvedValueOnce(new Response(null, { status: 500 }))
    .mockResolvedValueOnce(Response.json({ items: [sales], total: 2, limit: 1, offset: 0 }))
    .mockResolvedValueOnce(Response.json({
      items: [{ ...sales, id: 'ops', name: 'Operations', is_active: false }], total: 2, limit: 1, offset: 1,
    }))
  render(<DepartmentsPage session={session()} />)
  expect(screen.getByRole('status', { name: 'Loading departments' })).toBeTruthy()
  expect(await screen.findByRole('alert')).toBeTruthy()
  click('Try again')
  expect(await screen.findByText('Sales')).toBeTruthy()
  expect(screen.getByText('Active')).toBeTruthy()
  click('Next')
  expect(await screen.findByText('Inactive')).toBeTruthy()
  expect(screen.getByText('Operations')).toBeTruthy()
  expect(request).toHaveBeenLastCalledWith(expect.stringContaining('offset=1'), expect.objectContaining({ credentials: 'include' }))
})

it('validates creation, prevents duplicate submits and refreshes the empty directory', async () => {
  request.mockResolvedValueOnce(page()).mockResolvedValueOnce(me())
    .mockResolvedValueOnce(Response.json(sales, { status: 201 })).mockResolvedValueOnce(page(sales))
  render(<DepartmentsPage session={session()} />)
  expect(await screen.findByText('No departments yet')).toBeTruthy()
  click('Create department')
  confirm('Create department')
  expect(screen.getByRole('alert').textContent).toMatch(/Enter a department name/)
  fireEvent.change(screen.getByLabelText('Department name'), { target: { value: ' Sales ' } })
  fireEvent.change(screen.getByLabelText(/Description/), { target: { value: sales.description } })
  confirm('Create department')
  expect(dialog().getByRole<HTMLButtonElement>('button', { name: 'Saving…' }).disabled).toBe(true)
  fireEvent.submit(screen.getByLabelText('Department name').closest('form')!)
  expect(await screen.findByText('Sales was created.')).toBeTruthy()
  expect(await screen.findByText('Sales')).toBeTruthy()
  expect(request).toHaveBeenCalledTimes(4)
  expect(request).toHaveBeenCalledWith(root, expect.objectContaining({
    method: 'POST', body: JSON.stringify({ name: 'Sales', description: sales.description }),
  }))
})

it('keeps draft values and displays validation and duplicate-name errors', async () => {
  request.mockResolvedValueOnce(page()).mockResolvedValueOnce(me())
    .mockResolvedValueOnce(Response.json({ detail: [{ msg: 'Invalid department name.' }] }, { status: 422 }))
    .mockResolvedValueOnce(me())
    .mockResolvedValueOnce(Response.json({ detail: 'Name already exists.' }, { status: 409 }))
  render(<DepartmentsPage session={session()} />)
  await screen.findByText('No departments yet')
  click('Create department')
  fireEvent.change(screen.getByLabelText('Department name'), { target: { value: 'Sales' } })
  confirm('Create department')
  expect(await screen.findByText('Invalid department name.')).toBeTruthy()
  confirm('Create department')
  expect(await screen.findByText('Name already exists.')).toBeTruthy()
  expect(screen.getByDisplayValue('Sales')).toBeTruthy()
})

it('edits details, clears the description and confirms deactivation without deleting', async () => {
  const edited = { ...sales, name: 'Business', description: null }
  const inactive = { ...edited, is_active: false }
  request.mockResolvedValueOnce(page(sales)).mockResolvedValueOnce(Response.json(sales))
    .mockResolvedValueOnce(Response.json(edited)).mockResolvedValueOnce(Response.json(edited))
    .mockResolvedValueOnce(Response.json({ detail: 'Access denied.' }, { status: 403 }))
    .mockResolvedValueOnce(Response.json(inactive)).mockResolvedValueOnce(Response.json(inactive))
  render(<DepartmentsPage session={session()} />)
  fireEvent.click(await screen.findByText('Sales'))
  fireEvent.click(await screen.findByText('Edit department'))
  fireEvent.change(screen.getByLabelText('Department name'), { target: { value: 'Business' } })
  fireEvent.change(screen.getByLabelText(/Description/), { target: { value: '' } })
  confirm('Save changes')
  fireEvent.click(await screen.findByText('Business'))
  expect(request).toHaveBeenCalledWith(root + '/sales', expect.objectContaining({
    method: 'PATCH', body: JSON.stringify({ name: 'Business', description: null }),
  }))
  fireEvent.click(await screen.findByText('Deactivate department'))
  confirm('Cancel')
  expect(request).toHaveBeenCalledTimes(4)
  click('Deactivate department')
  confirm('Deactivate')
  expect(await screen.findByText('Access denied.')).toBeTruthy()
  confirm('Deactivate')
  expect(await screen.findByText('Business was deactivated.')).toBeTruthy()
  expect(request).toHaveBeenLastCalledWith(root + '/sales/deactivate', expect.objectContaining({ method: 'PATCH' }))
  expect(screen.getByText('Inactive')).toBeTruthy()
  fireEvent.click(screen.getByText('Business'))
  await screen.findByText('Created')
  expect(screen.queryByText('Deactivate department')).toBeNull()
})

it.each(['ADMIN', 'MEMBER'] as const)('allows %s to read details but not manage', async role => {
  request.mockResolvedValueOnce(page(sales)).mockResolvedValueOnce(Response.json(sales))
  render(<DepartmentsPage session={session(role)} />)
  fireEvent.click(await screen.findByText('Sales'))
  expect(await screen.findByText('Last updated')).toBeTruthy()
  expect(screen.queryByRole('button', { name: /create|edit|deactivate/i })).toBeNull()
})

it('discards old drafts and rejects foreign rows even when organization names match', async () => {
  request.mockResolvedValueOnce(page(sales)).mockResolvedValueOnce(page(sales))
  const view = render(<DepartmentsPage session={session()} />)
  await screen.findByText('Sales')
  click('Create department')
  view.rerender(<DepartmentsPage session={session('OWNER', 'beta')} />)
  expect(screen.queryByRole('dialog')).toBeNull()
  expect((await screen.findByRole('alert')).textContent).toMatch(/workspace has changed/)
  expect(screen.queryByText('Sales')).toBeNull()
})

it('does not create in a workspace selected by another tab', async () => {
  request.mockResolvedValueOnce(page()).mockResolvedValueOnce(me('beta'))
  render(<DepartmentsPage session={session()} />)
  await screen.findByText('No departments yet')
  click('Create department')
  fireEvent.change(screen.getByLabelText('Department name'), { target: { value: 'Sales' } })
  confirm('Create department')
  expect((await screen.findByRole('alert')).textContent).toMatch(/workspace has changed/)
  expect(request).toHaveBeenCalledTimes(2)
})
