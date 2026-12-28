import { useState } from 'react'
import type { OrgRole, Session } from '../auth/api'
import { formatDateTime } from '../applications/api'
import { ConfirmModal } from '../components/ConfirmModal'
import { Skeleton } from '../components/Skeleton'
import { StatusBadge } from '../components/StatusBadge'
import { Icon } from '../workspace/Icon'
import { canManageOrganization, getInitials, orgRoleLabels, roleBadgeTone } from './api'
import type { OrganizationMembershipRead } from './types'
import { useMembers } from './useOrgManagement'

const ROLE_TABS: Array<{ label: string; value?: OrgRole }> = [
  { label: 'All' },
  { label: orgRoleLabels.OWNER, value: 'OWNER' },
  { label: orgRoleLabels.ADMIN, value: 'ADMIN' },
  { label: orgRoleLabels.MEMBER, value: 'MEMBER' },
]

function MembersSkeleton() {
  return (
    <div className="divide-y divide-line" role="status" aria-label="Loading members">
      {Array.from({ length: 4 }).map((_, index) => (
        <div
          key={index}
          className="grid grid-cols-1 gap-3 px-5 py-4 md:grid-cols-5 md:items-center"
        >
          <div className="flex items-center gap-3 md:col-span-2">
            <Skeleton className="size-9 rounded-full" />
            <div className="space-y-2">
              <Skeleton className="h-4 w-36" />
              <Skeleton className="h-3 w-44" />
            </div>
          </div>
          <Skeleton className="h-5 w-18 rounded-full" />
          <Skeleton className="h-4 w-28" />
          <Skeleton className="h-8 w-20 md:justify-self-end" />
        </div>
      ))}
    </div>
  )
}

function ReadOnlyMemberView({
  session,
}: {
  session: Extract<Session, { context: 'org' }>
}) {
  return (
    <div className="grid gap-6">
      <div>
        <h1>Members</h1>
        <p className="mt-1.5 text-muted">
          View your membership details for {session.organization}.
        </p>
      </div>
      <div className="notice-banner notice-info" role="status">
        <Icon name="shield" size={18} />
        <span>
          Only organization Owners and Managers can view the full member directory or manage team roles.
        </span>
      </div>
      <section className="card overflow-hidden">
        <div className="card-header">
          <h2 className="flex items-center gap-2.5">
            <Icon name="user" size={18} />
            Your membership
          </h2>
        </div>
        <dl className="detail-dl sm:grid-cols-3">
          <div className="flex items-center gap-3 sm:col-span-3">
            <span className="grid size-11 shrink-0 place-items-center rounded-full border border-blue-100 bg-selected text-sm font-semibold text-primary">
              {getInitials(session.user.full_name)}
            </span>
            <div className="min-w-0">
              <p className="truncate font-semibold text-ink">{session.user.full_name}</p>
              <p className="truncate text-sm text-muted">{session.user.email}</p>
            </div>
          </div>
          <div>
            <dt>Role</dt>
            <dd>
              <StatusBadge
                label={orgRoleLabels[session.membership.role]}
                tone={roleBadgeTone(session.membership.role)}
              />
            </dd>
          </div>
          <div>
            <dt>Organization</dt>
            <dd>{session.organization}</dd>
          </div>
          <div>
            <dt>Joined</dt>
            <dd>{formatDateTime(session.membership.joinedAt)}</dd>
          </div>
        </dl>
      </section>
    </div>
  )
}

export function MembersPage({
  session,
}: {
  session: Extract<Session, { context: 'org' }>
}) {
  const actorRole = session.membership.role
  const canManage = canManageOrganization(actorRole)
  const {
    items,
    total,
    limit,
    offset,
    roleFilter,
    search,
    loading,
    error,
    actionError,
    actionNotice,
    pendingId,
    setOffset,
    changeRoleFilter,
    changeSearch,
    reload,
    changeRole,
    deleteMember,
    clearMessages,
  } = useMembers(canManage)

  const [roleTarget, setRoleTarget] = useState<OrganizationMembershipRead | null>(null)
  const [selectedRole, setSelectedRole] = useState<OrgRole>('MEMBER')
  const [removeTarget, setRemoveTarget] = useState<OrganizationMembershipRead | null>(null)

  if (!canManage) return <ReadOnlyMemberView session={session} />

  const assignableRoles: OrgRole[] =
    actorRole === 'OWNER' ? ['MEMBER', 'ADMIN', 'OWNER'] : ['MEMBER', 'ADMIN']
  const rangeStart = total === 0 ? 0 : offset + 1
  const rangeEnd = Math.min(offset + items.length, total)
  const hasPrev = offset > 0
  const hasNext = offset + limit < total

  function canEditMember(member: OrganizationMembershipRead): boolean {
    if (member.user_id === session.membership.userId) return false
    if (actorRole === 'ADMIN' && member.role === 'OWNER') return false
    return true
  }

  function canRemoveFromOrganization(member: OrganizationMembershipRead) {
    return actorRole === 'OWNER' || (member.role === 'MEMBER' && member.has_department_memberships === false)
  }

  function openRoleModal(member: OrganizationMembershipRead) {
    clearMessages()
    setSelectedRole(member.role)
    setRoleTarget(member)
  }

  async function confirmRoleChange() {
    if (!roleTarget) return
    if (selectedRole === roleTarget.role) {
      setRoleTarget(null)
      return
    }
    const ok = await changeRole(roleTarget.id, selectedRole)
    if (ok) setRoleTarget(null)
  }

  async function confirmRemove() {
    if (!removeTarget) return
    const ok = await deleteMember(removeTarget.id, removeTarget.user.full_name)
    if (ok) setRemoveTarget(null)
  }

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1>Members</h1>
          <p className="mt-1.5 text-muted">
            Manage people and roles inside {session.organization}.
          </p>
        </div>
        <button
          type="button"
          className="button-secondary"
          disabled={loading}
          onClick={reload}
        >
          <Icon name="refresh" size={16} />
          Refresh
        </button>
      </div>

      {actionNotice && (
        <div className="notice-banner notice-success" role="status">
          <Icon name="checkCircle" size={18} />
          <span>{actionNotice}</span>
        </div>
      )}

      {actionError && !roleTarget && (
        <div className="notice-banner notice-danger" role="alert">
          <Icon name="alert" size={18} />
          <span>{actionError}</span>
        </div>
      )}

      <section className="card overflow-hidden" aria-label="Organization members">
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div className="filter-tabs" role="group" aria-label="Filter members by role">
            {ROLE_TABS.map(tab => (
              <button
                key={tab.label}
                type="button"
                className="filter-tab"
                aria-pressed={roleFilter === tab.value}
                onClick={() => changeRoleFilter(tab.value)}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <label className="toolbar-search">
            <Icon name="search" size={17} />
            <input
              type="search"
              placeholder="Search name or email…"
              aria-label="Search members"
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
            <h2>Unable to load members</h2>
            <p>{error}</p>
            <button type="button" className="button mt-5" onClick={reload}>
              Try again
            </button>
          </div>
        ) : loading ? (
          <MembersSkeleton />
        ) : items.length === 0 ? (
          <div className="empty-state">
            <span className="tile members">
              <Icon name="members" size={24} />
            </span>
            <h2>No members found</h2>
            <p>
              {search.trim() || roleFilter
                ? 'Try clearing your search or choosing a different role filter.'
                : 'Members who accept invitations will appear here.'}
            </p>
            {(search.trim() || roleFilter) && (
              <button
                type="button"
                className="button-secondary mt-5"
                onClick={() => {
                  changeSearch('')
                  changeRoleFilter(undefined)
                }}
              >
                Clear filters
              </button>
            )}
          </div>
        ) : (
          <>
            <div className="apps-table-wrap">
              <table className="apps-table">
                <thead>
                  <tr>
                    <th scope="col">Member</th>
                    <th scope="col">Role</th>
                    <th scope="col">Joined</th>
                    <th scope="col" className="text-right">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {items.map(member => {
                    const isSelf = member.user_id === session.membership.userId
                    const editable = canEditMember(member)
                    const busy = pendingId === member.id
                    return (
                      <tr key={member.id}>
                        <td>
                          <div className="flex items-center gap-3">
                            <span
                              className="grid size-9 shrink-0 place-items-center rounded-full border border-blue-100 bg-selected text-xs font-semibold text-primary"
                              aria-hidden="true"
                            >
                              {getInitials(member.user.full_name)}
                            </span>
                            <div className="min-w-0">
                              <div className="flex items-center gap-2">
                                <span className="truncate font-semibold text-ink">
                                  {member.user.full_name}
                                </span>
                                {isSelf && (
                                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[0.6875rem] font-medium text-muted">
                                    You
                                  </span>
                                )}
                              </div>
                              <div className="truncate text-xs text-muted">
                                {member.user.email}
                              </div>
                            </div>
                          </div>
                        </td>
                        <td>
                          <StatusBadge
                            label={orgRoleLabels[member.role]}
                            tone={roleBadgeTone(member.role)}
                          />
                        </td>
                        <td className="whitespace-nowrap text-muted">
                          {formatDateTime(member.joined_at)}
                        </td>
                        <td className="text-right">
                          {editable ? (
                            <div className="inline-flex items-center justify-end gap-2">
                              <button
                                type="button"
                                className="button-secondary min-h-8 px-2.5 text-xs"
                                disabled={busy}
                                onClick={() => openRoleModal(member)}
                              >
                                Change role
                              </button>
                              {canRemoveFromOrganization(member) && <button
                                type="button"
                                className="icon-button text-red-600 hover:bg-red-50 hover:text-red-700"
                                aria-label={`Remove ${member.user.full_name}`}
                                title="Remove member"
                                disabled={busy}
                                onClick={() => {
                                  clearMessages()
                                  setRemoveTarget(member)
                                }}
                              >
                                <Icon name="trash" size={16} />
                              </button>}
                            </div>
                          ) : (
                            <span className="text-xs text-muted">
                              {isSelf ? 'Current user' : 'Protected'}
                            </span>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <div className="apps-mobile-list">
              {items.map(member => {
                const isSelf = member.user_id === session.membership.userId
                const editable = canEditMember(member)
                const busy = pendingId === member.id
                return (
                  <div key={member.id} className="p-4">
                    <div className="flex items-start justify-between gap-3">
                      <div className="flex min-w-0 items-center gap-3">
                        <span
                          className="grid size-9 shrink-0 place-items-center rounded-full border border-blue-100 bg-selected text-xs font-semibold text-primary"
                          aria-hidden="true"
                        >
                          {getInitials(member.user.full_name)}
                        </span>
                        <div className="min-w-0">
                          <p className="truncate font-semibold text-ink">
                            {member.user.full_name}
                            {isSelf && (
                              <span className="ml-1.5 rounded bg-slate-100 px-1.5 py-0.5 text-[0.6875rem] font-medium text-muted">
                                You
                              </span>
                            )}
                          </p>
                          <p className="truncate text-xs text-muted">
                            {member.user.email}
                          </p>
                        </div>
                      </div>
                      <StatusBadge
                        label={orgRoleLabels[member.role]}
                        tone={roleBadgeTone(member.role)}
                      />
                    </div>
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
                      <span className="text-xs text-muted">
                        Joined {formatDateTime(member.joined_at)}
                      </span>
                      {editable && (
                        <div className="flex items-center gap-2">
                          <button
                            type="button"
                            className="button-secondary min-h-8 px-2.5 text-xs"
                            disabled={busy}
                            onClick={() => openRoleModal(member)}
                          >
                            Change role
                          </button>
                          {canRemoveFromOrganization(member) && <button
                            type="button"
                            className="button-danger min-h-8 px-2.5 text-xs"
                            disabled={busy}
                            onClick={() => {
                              clearMessages()
                              setRemoveTarget(member)
                            }}
                          >
                            Remove
                          </button>}
                        </div>
                      )}
                    </div>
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

      <ConfirmModal
        open={roleTarget !== null}
        title="Change member role"
        description={
          roleTarget
            ? `Update permissions for ${roleTarget.user.full_name} (${roleTarget.user.email}).`
            : ''
        }
        confirmLabel={pendingId ? 'Saving…' : 'Save role'}
        busy={pendingId !== null}
        onCancel={() => {
          if (!pendingId) setRoleTarget(null)
        }}
        onConfirm={confirmRoleChange}
      >
        <label htmlFor="member-role-select" className="mb-1.5 block text-sm font-medium">
          Role
        </label>
        <select
          id="member-role-select"
          className="block h-11 w-full rounded-control border border-slate-300 bg-surface px-3.5 text-sm text-ink shadow-panel outline-none focus:border-primary focus:ring-3 focus:ring-blue-100"
          value={selectedRole}
          disabled={pendingId !== null}
          onChange={event => setSelectedRole(event.target.value as OrgRole)}
        >
          {assignableRoles.map(role => (
            <option key={role} value={role}>
              {orgRoleLabels[role]}
            </option>
          ))}
        </select>
        {actionError && <p className="mt-3 text-sm text-red-800" role="alert">{actionError}</p>}
      </ConfirmModal>

      <ConfirmModal
        open={removeTarget !== null}
        title="Remove member?"
        description={
          removeTarget
            ? `Remove ${removeTarget.user.full_name} (${removeTarget.user.email}) from ${session.organization}? Their account stays intact for any other organizations they belong to.`
            : ''
        }
        confirmLabel={pendingId ? 'Removing…' : 'Remove member'}
        confirmTone="danger"
        busy={pendingId !== null}
        onCancel={() => {
          if (!pendingId) setRemoveTarget(null)
        }}
        onConfirm={confirmRemove}
      />
    </div>
  )
}
