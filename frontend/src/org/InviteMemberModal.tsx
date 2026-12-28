import { useState } from 'react'
import { ConfirmModal } from '../components/ConfirmModal'
import { orgRoleLabels } from './api'
import type { InvitableRole } from './types'

const EMAIL_RE = /^[^\s@.]+(?:\.[^\s@.]+)*@[^\s@.]+(?:\.[^\s@.]+)+$/

export function InviteMemberModal({
  departmentName,
  open,
  busy,
  onClose,
  onSubmit,
}: {
  departmentName?: string
  open: boolean
  busy: boolean
  onClose: () => void
  onSubmit: (email: string, role: InvitableRole) => Promise<{ ok: boolean; error?: string }>
}) {
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<InvitableRole>('MEMBER')
  const [error, setError] = useState('')

  function resetAndClose() {
    setEmail('')
    setRole('MEMBER')
    setError('')
    onClose()
  }

  async function handleConfirm() {
    if (busy) return
    const normalized = email.trim().toLowerCase()
    if (!normalized || !EMAIL_RE.test(normalized)) {
      setError('Enter a valid email address.')
      return
    }
    setError('')
    const result = await onSubmit(normalized, departmentName ? 'MEMBER' : role)
    if (result.ok) {
      resetAndClose()
    } else if (result.error) {
      setError(result.error)
    }
  }

  return (
    <ConfirmModal
      open={open}
      title={departmentName ? 'Invite Employee' : 'Invite member'}
      description={departmentName
        ? `Send an invitation to join ${departmentName} as an Employee.`
        : 'Send an email invitation to join your organization workspace.'}
      confirmLabel={busy ? 'Sending…' : 'Send invitation'}
      busy={busy}
      onCancel={() => {
        if (!busy) resetAndClose()
      }}
      onConfirm={() => {
        void handleConfirm()
      }}
    >
      <div className="grid gap-4">
        <div>
          <label htmlFor="invite-email" className="mb-1.5 block text-sm font-medium">
            Email address <span className="text-red-600">*</span>
          </label>
          <input
            id="invite-email"
            type="email"
            placeholder="colleague@company.com"
            autoComplete="email"
            value={email}
            disabled={busy}
            aria-invalid={Boolean(error)}
            className="block h-11 w-full rounded-control border border-slate-300 bg-surface px-3.5 text-sm text-ink shadow-panel outline-none placeholder:text-slate-500 focus:border-primary focus:ring-3 focus:ring-blue-100 disabled:bg-canvas"
            onChange={event => {
              setEmail(event.target.value)
              if (error) setError('')
            }}
            onKeyDown={event => {
              if (event.key === 'Enter') {
                event.preventDefault()
                void handleConfirm()
              }
            }}
          />
        </div>
        {!departmentName && <div>
          <label htmlFor="invite-role" className="mb-1.5 block text-sm font-medium">
            Role
          </label>
          <select
            id="invite-role"
            value={role}
            disabled={busy}
            className="block h-11 w-full rounded-control border border-slate-300 bg-surface px-3.5 text-sm text-ink shadow-panel outline-none focus:border-primary focus:ring-3 focus:ring-blue-100 disabled:bg-canvas"
            onChange={event => setRole(event.target.value as InvitableRole)}
          >
            <option value="MEMBER">{orgRoleLabels.MEMBER}</option>
            <option value="ADMIN">{orgRoleLabels.ADMIN}</option>
          </select>
        </div>}
        {error && (
          <p className="rounded-control border border-red-200 bg-red-50 px-3.5 py-2.5 text-sm text-red-800" role="alert">
            {error}
          </p>
        )}
      </div>
    </ConfirmModal>
  )
}
