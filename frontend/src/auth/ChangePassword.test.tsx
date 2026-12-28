// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ChangePassword } from './ChangePassword'
import { App } from '../App'

const current = 'Previous!Password42'
const next = '  Untrimmed River!53  '
const policy = {
  password_min_length: 15, password_max_length: 128,
  require_uppercase: true, require_number: true, require_special_character: true,
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  history.replaceState(null, '', '/')
})

async function setup() {
  const request = vi.fn().mockResolvedValueOnce(Response.json(policy))
  vi.stubGlobal('fetch', request)
  const changed = vi.fn()
  render(<ChangePassword context="platform" onChanged={changed} />)
  await screen.findByText(/15–128 characters/)
  const fields = ['Current password', 'New password', 'Confirm new password'].map(label =>
    screen.getByLabelText<HTMLInputElement>(label),
  )
  const submit = screen.getByRole('button', { name: 'Change password' }) as HTMLButtonElement
  return { request, changed, fields, submit }
}

function fill(fields: HTMLInputElement[], confirmation = next) {
  fields.forEach((field, index) => {
    fireEvent.change(field, { target: { value: [current, next, confirmation][index] } })
  })
}

it('masks all three fields and toggles each independently', async () => {
  const { fields } = await setup()
  expect(fields.map(field => field.autocomplete)).toEqual(['current-password', 'new-password', 'new-password'])
  for (const [index, label] of ['current password', 'new password', 'confirm new password'].entries()) {
    fireEvent.click(screen.getByLabelText('Show ' + label))
    fields.forEach((field, i) => expect(field.type).toBe(index === i ? 'text' : 'password'))
    fireEvent.click(screen.getByLabelText('Hide ' + label))
    expect(fields[index].type).toBe('password')
  }
})

it('prevents mismatched confirmation and password reuse without a POST', async () => {
  const { fields, request, submit } = await setup()
  fill(fields, 'mistake')
  fireEvent.click(submit)
  expect(screen.getByRole('alert').textContent).toMatch(/do not match/)
  fill(fields)
  fireEvent.change(fields[0], { target: { value: next } })
  fireEvent.click(submit)
  expect(screen.getByRole('alert').textContent).toMatch(/different/)
  expect(request).toHaveBeenCalledTimes(1)
})

it('prevents duplicate submissions, preserves spaces and clears fields on success', async () => {
  const { fields, request, submit, changed } = await setup()
  let finish!: (response: Response) => void
  request.mockReturnValueOnce(new Promise<Response>(resolve => { finish = resolve }))
  fill(fields)
  fireEvent.click(submit)
  expect(submit.disabled).toBe(true)
  fireEvent.submit(submit.form!)
  expect(request).toHaveBeenCalledTimes(2)
  expect(request).toHaveBeenLastCalledWith('/api/v1/auth/change-password', expect.objectContaining({
    method: 'POST', credentials: 'include',
    headers: expect.objectContaining({ 'X-KP-Password-Change': '1' }),
    body: JSON.stringify({ current_password: current, new_password: next, confirm_new_password: next }),
  }))
  finish(Response.json({ message: 'Password changed.' }))
  await waitFor(() => expect(changed).toHaveBeenCalledOnce())
  expect(fields.map(field => field.value)).toEqual(['', '', ''])
})

it('shows a safe error instead of echoing a rejected password', async () => {
  const { fields, request, submit, changed } = await setup()
  request.mockResolvedValueOnce(Response.json({ detail: next }, { status: 400 }))
  fill(fields)
  fireEvent.click(submit)
  expect((await screen.findByRole('alert')).textContent).toMatch(/verify your current password/)
  expect(document.body.textContent).not.toContain(next)
  expect(submit.disabled).toBe(false)
  expect(changed).not.toHaveBeenCalled()
})

it('uses the workspace cookie route and presents success on the sign-in page', async () => {
  history.replaceState(null, '', '/org/settings')
  vi.stubGlobal('matchMedia', () => ({ addEventListener: vi.fn(), removeEventListener: vi.fn() }))
  const request = vi.fn()
    .mockResolvedValueOnce(Response.json({
      user: { id: 'user', full_name: 'Sam Lee', email: 'sam@example.com' },
      organization: { id: 'acme', name: 'Acme' },
      membership: { id: 'member', role: 'MEMBER', joined_at: '2026-01-01' },
    }))
    .mockResolvedValueOnce(Response.json(policy))
    .mockResolvedValueOnce(Response.json({ message: 'Password changed.' }))
  vi.stubGlobal('fetch', request)
  render(<App />)
  await screen.findByText(/15–128 characters/)
  fill(['Current password', 'New password', 'Confirm new password'].map(label => screen.getByLabelText(label)))
  fireEvent.click(screen.getByRole('button', { name: 'Change password' }))
  expect(await screen.findByText(/Password changed. Sign in again/)).toBeTruthy()
  expect(request).toHaveBeenLastCalledWith('/api/v1/org/auth/change-password', expect.anything())
  expect(location.pathname).toBe('/org/login')
  expect(screen.queryByLabelText('Current password')).toBeNull()
})
