import { useState } from 'react'
import type { Session } from '../auth/api'
import { formatDateTime } from '../applications/api'
import { ConfirmModal } from '../components/ConfirmModal'
import { Skeleton } from '../components/Skeleton'
import { StatusBadge } from '../components/StatusBadge'
import { Icon } from '../workspace/Icon'
import { canManageOrganization, invitationStatusBadge, orgRoleLabels, roleBadgeTone } from './api'
import { InviteMemberModal } from './InviteMemberModal'
import type { InvitationRead, InvitationStatus } from './types'
import { useInvitations } from './useOrgManagement'

const STATUS_TABS: Array<{ label: string; value?: InvitationStatus }> = [
  { label: 'All' },
  { label: 'Pending', value: 'PENDING' },
  { label: 'Accepted', value: 'ACCEPTED' },
  { label: 'Expired', value: 'EXPIRED' },
  { label: 'Revoked', value: 'REVOKED' },
]

function InvitationsSkeleton() {
  return (
    <div className="divide-y divide-line" role="status" aria-label="Loading invitations">
      {Array.from({ length: 4 }).map((_, index) => (
        <div
          key={index}
          className="grid grid-cols-1 gap-3 px-5 py-4 md:grid-cols-6 md:items-center"
        >
          <Skeleton className="h-4 w-44" />
          <Skeleton className="h-5 w-16 rounded-full" />
          <Skeleton className="h-5 w-18 rounded-full" />
          <Skeleton className="h-4 w-24" />
          <Skeleton className="h-4 w-24" />
          <Skeleton className="h-8 w-24 md:justify-self-end" />
        </div>
      ))}
    </div>
  )
}

function ReadOnlyInvitationsView({
  organization,
}: {
  organization: string
}) {
  return (
    <div className="grid gap-6">
      <div>
        <h1>Invitations</h1>
        <p className="mt-1.5 text-muted">
          Team invitations for {organization}.
        </p>
      </div>
      <div className="notice-banner notice-info" role="status">
        <Icon name="shield" size={18} />
        <span>
          Only Owners and Managers with an assigned department can manage invitations.
        </span>
      </div>
      <section className="card empty-state">
        <span className="tile invitations">
          <Icon name="invitations" size={24} />
        </span>
        <h2>Read-only access</h2>
        <p>Contact an organization Owner or Manager if someone needs to be invited.</p>
      </section>
    </div>
  )
}

export function InvitationsPage({
  session,
}: {
  session: Extract<Session, { context: 'org' }>
}) {
  const actorRole = session.membership.role
  const departmentId = session.membership.managedDepartmentId ?? undefined
  const canManage = canManageOrganization(actorRole) && (actorRole === 'OWNER' || Boolean(departmentId))
  const {
    items,
    memberNames,
    total,
    limit,
    offset,
    statusFilter,
    search,
    loading,
    error,
    actionError,
    actionNotice,
    pendingId,
    inviting,
    setOffset,
    changeStatusFilter,
    changeSearch,
    reload,
    sendInvite,
    handleResend,
    handleRevoke,
  } = useInvitations(canManage, departmentId)

  const [inviteOpen, setInviteOpen] = useState(false)
  const [revokeTarget, setRevokeTarget] = useState<InvitationRead | null>(null)

  if (!canManage) return <ReadOnlyInvitationsView organization={session.organization} />

  const rangeStart = total === 0 ? 0 : offset + 1
  const rangeEnd = Math.min(offset + items.length, total)
  const hasPrev = offset > 0
  const hasNext = offset + limit < total

  function canAct(invitation: InvitationRead): boolean {
    if (invitation.status !== 'PENDING' && invitation.status !== 'EXPIRED') return false
    if (actorRole === 'ADMIN' && invitation.role === 'OWNER') return false
    return true
  }

  function inviterLabel(invitedBy: string | null): string {
    if (!invitedBy) return '—'
    return memberNames[invitedBy] ?? 'Administrator'
  }

  async function confirmRevoke() {
    if (!revokeTarget) return
    const ok = await handleRevoke(revokeTarget.id, revokeTarget.email)
    if (ok) setRevokeTarget(null)
  }

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1>Invitations</h1>
          <p className="mt-1.5 text-muted">
            Invite new teammates and track pending invitations for {session.organization}.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            className="button-secondary"
            disabled={loading}
            onClick={reload}
          >
            <Icon name="refresh" size={16} />
            Refresh
          </button>
          {actorRole === 'OWNER' ? <button
            type="button"
            className="button"
            onClick={() => setInviteOpen(true)}
          >
            <Icon name="plus" size={16} />
            Invite Member
          </button> : <a className="button" href="/org/departments">Go to departments</a>}
        </div>
      </div>

      {actionNotice && (
        <div className="notice-banner notice-success" role="status">
          <Icon name="checkCircle" size={18} />
          <span>{actionNotice}</span>
        </div>
      )}

      {actionError && (
        <div className="notice-banner notice-danger" role="alert">
          <Icon name="alert" size={18} />
          <span>{actionError}</span>
        </div>
      )}

      <section className="card overflow-hidden" aria-label="Organization invitations">
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div className="filter-tabs" role="group" aria-label="Filter invitations by status">
            {STATUS_TABS.map(tab => (
              <button
                key={tab.label}
                type="button"
                className="filter-tab"
                aria-pressed={statusFilter === tab.value}
                onClick={() => changeStatusFilter(tab.value)}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <label className="toolbar-search">
            <Icon name="search" size={17} />
            <input
              type="search"
              placeholder="Search email…"
              aria-label="Search invitations"
              value={search}
              onChange={event => changeSearch(event.target.value)}
            />
          </label>
        </div>

        {error ? (
          <div className="empty-state" role="alert">
            <span className="tile bg-red-50 text-red-700">
              <Icon name="alert" size={24} />
            </span>
            <h2>Unable to load invitations</h2>
            <p>{error}</p>
            <button type="button" className="button mt-5" onClick={reload}>
              Try again
            </button>
          </div>
        ) : loading ? (
          <InvitationsSkeleton />
        ) : items.length === 0 ? (
          <div className="empty-state">
            <span className="tile invitations">
              <Icon name="invitations" size={24} />
            </span>
            <h2>No invitations found</h2>
            <p>
              {search.trim() || statusFilter
                ? 'Try clearing your search or choosing a different status filter.'
                : 'Send an invitation to add teammates to your workspace.'}
            </p>
            {search.trim() || statusFilter ? (
              <button
                type="button"
                className="button-secondary mt-5"
                onClick={() => {
                  changeSearch('')
                  changeStatusFilter(undefined)
                }}
              >
                Clear filters
              </button>
            ) : actorRole === 'OWNER' && (
              <button
                type="button"
                className="button mt-5"
                onClick={() => setInviteOpen(true)}
              >
                <Icon name="plus" size={16} />
                Invite Member
              </button>
            )}
          </div>
        ) : (
          <>
            <div className="apps-table-wrap">
              <table className="apps-table">
                <thead>
                  <tr>
                    <th scope="col">Email</th>
                    <th scope="col">Role</th>
                    <th scope="col">Status</th>
                    <th scope="col">Invited by</th>
                    <th scope="col">Created</th>
                    <th scope="col">Expires</th>
                    <th scope="col" className="text-right">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {items.map(invitation => {
                    const statusBadge = invitationStatusBadge(invitation.status)
                    const actionable = canAct(invitation)
                    const busy = pendingId === invitation.id
                    return (
                      <tr key={invitation.id}>
                        <td className="font-medium wrap-anywhere text-ink">
                          {invitation.email}
                          {invitation.department_name && (
                            <p className="mt-1 text-xs text-muted">{invitation.department_name}</p>
                          )}
                        </td>
                        <td>
                          <StatusBadge
                            label={orgRoleLabels[invitation.role]}
                            tone={roleBadgeTone(invitation.role)}
                          />
                        </td>
                        <td>
                          <StatusBadge
                            label={statusBadge.label}
                            tone={statusBadge.tone}
                          />
                        </td>
                        <td className="whitespace-nowrap text-muted">
                          {inviterLabel(invitation.invited_by)}
                        </td>
                        <td className="whitespace-nowrap text-muted">
                          {formatDateTime(invitation.created_at)}
                        </td>
                        <td className="whitespace-nowrap text-muted">
                          {formatDateTime(invitation.expires_at)}
                        </td>
                        <td className="text-right">
                          {actionable ? (
                            <div className="inline-flex items-center justify-end gap-2">
                              <button
                                type="button"
                                className="button-secondary min-h-8 px-2.5 text-xs"
                                disabled={busy}
                                onClick={() => {
                                  void handleResend(invitation.id, invitation.email)
                                }}
                              >
                                {busy ? 'Working…' : 'Resend'}
                              </button>
                              <button
                                type="button"
                                className="button-danger min-h-8 px-2.5 text-xs"
                                disabled={busy}
                                onClick={() => setRevokeTarget(invitation)}
                              >
                                Revoke
                              </button>
                            </div>
                          ) : (
                            <span className="text-xs text-muted">—</span>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <div className="apps-mobile-list">
              {items.map(invitation => {
                const statusBadge = invitationStatusBadge(invitation.status)
                const actionable = canAct(invitation)
                const busy = pendingId === invitation.id
                return (
                  <div key={invitation.id} className="p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-ink">
                          {invitation.email}
                        </p>
                        {invitation.department_name && (
                          <p className="mt-1 wrap-anywhere text-xs text-muted">{invitation.department_name}</p>
                        )}
                        <div className="mt-1.5 flex flex-wrap items-center gap-2">
                          <StatusBadge
                            label={orgRoleLabels[invitation.role]}
                            tone={roleBadgeTone(invitation.role)}
                          />
                          <StatusBadge
                            label={statusBadge.label}
                            tone={statusBadge.tone}
                          />
                        </div>
                      </div>
                    </div>
                    <div className="mt-3 grid gap-1 text-xs text-muted">
                      <span>Invited by: {inviterLabel(invitation.invited_by)}</span>
                      <span>Created: {formatDateTime(invitation.created_at)}</span>
                      <span>Expires: {formatDateTime(invitation.expires_at)}</span>
                    </div>
                    {actionable && (
                      <div className="mt-3 flex items-center gap-2">
                        <button
                          type="button"
                          className="button-secondary min-h-8 px-3 text-xs"
                          disabled={busy}
                          onClick={() => {
                            void handleResend(invitation.id, invitation.email)
                          }}
                        >
                          {busy ? 'Working…' : 'Resend'}
                        </button>
                        <button
                          type="button"
                          className="button-danger min-h-8 px-3 text-xs"
                          disabled={busy}
                          onClick={() => setRevokeTarget(invitation)}
                        >
                          Revoke
                        </button>
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </>
        )}

        {!error && !loading && total > 0 && (
          <div className="pagination-bar">
            <span>
              Showing <strong className="text-ink">{rangeStart}</strong>–
              <strong className="text-ink">{rangeEnd}</strong> of{' '}
              <strong className="text-ink">{total}</strong>
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                className="button-secondary min-h-9 px-3 text-xs"
                disabled={!hasPrev}
                onClick={() => setOffset(Math.max(0, offset - limit))}
              >
                <Icon name="chevronLeft" size={15} />
                Previous
              </button>
              <button
                type="button"
                className="button-secondary min-h-9 px-3 text-xs"
                disabled={!hasNext}
                onClick={() => setOffset(offset + limit)}
              >
                Next
                <Icon name="chevronRight" size={15} />
              </button>
            </div>
          </div>
        )}
      </section>

      {actorRole === 'OWNER' && <InviteMemberModal
        open={inviteOpen}
        busy={inviting}
        onClose={() => setInviteOpen(false)}
        onSubmit={sendInvite}
      />}

      <ConfirmModal
        open={revokeTarget !== null}
        title="Revoke invitation?"
        description={
          revokeTarget
            ? `Revoke the invitation sent to ${revokeTarget.email}? The existing link will immediately stop working.`
            : ''
        }
        confirmLabel={pendingId ? 'Revoking…' : 'Revoke invitation'}
        confirmTone="danger"
        busy={pendingId !== null}
        onCancel={() => {
          if (!pendingId) setRevokeTarget(null)
        }}
        onConfirm={() => {
          void confirmRevoke()
        }}
      />
    </div>
  )
}
