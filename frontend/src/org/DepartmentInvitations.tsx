import { useState } from 'react'
import { formatDateTime } from '../applications/api'
import type { Department } from './departmentApi'
import { InviteMemberModal } from './InviteMemberModal'
import { useInvitations } from './useOrgManagement'

export function DepartmentInvitations({ department }: { department: Department }) {
  const [open, setOpen] = useState(false)
  const {
    items, total, offset, limit, setOffset, loading, error, reload, inviting, sendInvite, actionNotice,
  } = useInvitations(true, department.id, true)

  return (
    <section aria-label="Employee invitations" className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3>Pending invitations</h3>
        <button className="button" onClick={() => setOpen(true)}>Invite Employee</button>
      </div>
      {actionNotice && <p role="status" className="notice-banner notice-success wrap-anywhere">{actionNotice}</p>}
      {loading ? <p role="status">Loading invitations…</p> : error ? (
        <div role="alert" className="notice-banner notice-danger">
          {error}<button className="text-link" onClick={reload}>Retry</button>
        </div>
      ) : total === 0 ? <p className="text-muted">No pending invitations.</p> : (
        <ul className="divide-y divide-line">
          {items.map(invite => (
            <li key={invite.id} className="flex flex-wrap justify-between gap-2 py-2">
              <span className="wrap-anywhere">{invite.email}</span>
              <span className="text-sm text-muted">Expires {formatDateTime(invite.expires_at)}</span>
            </li>
          ))}
        </ul>
      )}
      {total > limit && (
        <div className="flex gap-2">
          <button className="button-secondary" disabled={!offset} onClick={() => setOffset(offset - limit)}>Previous</button>
          <button className="button-secondary" disabled={offset + limit >= total} onClick={() => setOffset(offset + limit)}>Next</button>
        </div>
      )}
      <InviteMemberModal open={open} busy={inviting} departmentName={department.name}
        onClose={() => setOpen(false)} onSubmit={sendInvite} />
    </section>
  )
}
