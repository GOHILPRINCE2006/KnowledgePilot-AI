import { useCallback, useEffect, useState } from 'react'
import type { OrgRole } from '../auth/api'
import {
  createInvitation,
  listInvitations,
  listMembers,
  OrgApiError,
  orgRoleLabels,
  removeMember,
  resendInvitation,
  revokeInvitation,
  updateMemberRole,
} from './api'
import {
  ORG_PAGE_SIZE,
  type InvitableRole,
  type InvitationRead,
  type InvitationStatus,
  type OrganizationMembershipRead,
} from './types'

export function useMembers(enabled: boolean) {
  const [items, setItems] = useState<OrganizationMembershipRead[]>([])
  const [total, setTotal] = useState(0)
  const [roleFilter, setRoleFilter] = useState<OrgRole | undefined>()
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(enabled)
  const [error, setError] = useState('')
  const [actionError, setActionError] = useState('')
  const [actionNotice, setActionNotice] = useState('')
  const [pendingId, setPendingId] = useState<string | null>(null)
  const [reloadTick, setReloadTick] = useState(0)

  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    let active = true

    async function load() {
      setLoading(true)
      setError('')
      try {
        const result = await listMembers({
          role: roleFilter,
          search,
          limit: ORG_PAGE_SIZE,
          offset,
          signal: controller.signal,
        })
        if (!active) return
        setItems(result.items)
        setTotal(result.total)
      } catch (failure) {
        if (!active || controller.signal.aborted) return
        setError(
          failure instanceof OrgApiError
            ? failure.message
            : 'Unable to load members. Check your connection and try again.',
        )
      } finally {
        if (active) setLoading(false)
      }
    }

    void load()
    return () => {
      active = false
      controller.abort()
    }
  }, [enabled, roleFilter, search, offset, reloadTick])

  const reload = useCallback(() => {
    setReloadTick(tick => tick + 1)
  }, [])

  const changeRoleFilter = useCallback((next?: OrgRole) => {
    setRoleFilter(next)
    setOffset(0)
  }, [])

  const changeSearch = useCallback((next: string) => {
    setSearch(next)
    setOffset(0)
  }, [])

  const changeRole = useCallback(
    async (membershipId: string, role: OrgRole) => {
      if (pendingId) return false
      setPendingId(membershipId)
      setActionError('')
      setActionNotice('')
      try {
        const updated = await updateMemberRole(membershipId, role)
        setItems(current =>
          current.map(item => (item.id === membershipId ? updated : item)),
        )
        setActionNotice(`${updated.user.full_name}'s role updated to ${orgRoleLabels[updated.role]}.`)
        return true
      } catch (failure) {
        setActionError(
          failure instanceof OrgApiError
            ? failure.message
            : 'Could not update member role. Please try again.',
        )
        return false
      } finally {
        setPendingId(null)
      }
    },
    [pendingId],
  )

  const deleteMember = useCallback(
    async (membershipId: string, name: string) => {
      if (pendingId) return false
      setPendingId(membershipId)
      setActionError('')
      setActionNotice('')
      try {
        await removeMember(membershipId)
        setItems(current => current.filter(item => item.id !== membershipId))
        setTotal(current => Math.max(0, current - 1))
        setActionNotice(`${name} was removed from the organization.`)
        return true
      } catch (failure) {
        setActionError(
          failure instanceof OrgApiError
            ? failure.message
            : 'Could not remove member. Please try again.',
        )
        return false
      } finally {
        setPendingId(null)
      }
    },
    [pendingId],
  )

  return {
    items,
    total,
    limit: ORG_PAGE_SIZE,
    offset,
    roleFilter,
    search,
    loading: enabled && loading,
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
    clearMessages: () => {
      setActionError('')
      setActionNotice('')
    },
  }
}

export function useInvitations(enabled: boolean, departmentId?: string, pendingOnly = false) {
  const [items, setItems] = useState<InvitationRead[]>([])
  const [memberNames, setMemberNames] = useState<Record<string, string>>({})
  const [total, setTotal] = useState(0)
  const [statusFilter, setStatusFilter] = useState<InvitationStatus | undefined>()
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(enabled)
  const [error, setError] = useState('')
  const [actionError, setActionError] = useState('')
  const [actionNotice, setActionNotice] = useState('')
  const [pendingId, setPendingId] = useState<string | null>(null)
  const [inviting, setInviting] = useState(false)
  const [reloadTick, setReloadTick] = useState(0)

  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    let active = true

    async function load() {
      setLoading(true)
      setError('')
      try {
        const [invResult, memResult] = await Promise.all([
          listInvitations({
            departmentId,
            status: pendingOnly ? 'PENDING' : statusFilter,
            search,
            limit: ORG_PAGE_SIZE,
            offset,
            signal: controller.signal,
          }),
          pendingOnly ? null : listMembers({ limit: 100, offset: 0, signal: controller.signal }).catch(
            () => null,
          ),
        ])
        if (!active) return
        if (departmentId && invResult.items.some(item => item.department_id !== departmentId)) {
          throw new OrgApiError(403, 'Your department assignment has changed. Refresh the page.')
        }
        setItems(invResult.items)
        setTotal(invResult.total)
        if (memResult) {
          const map: Record<string, string> = {}
          for (const member of memResult.items) {
            map[member.user_id] = member.user.full_name
          }
          setMemberNames(map)
        }
      } catch (failure) {
        if (!active || controller.signal.aborted) return
        setError(
          failure instanceof OrgApiError
            ? failure.message
            : 'Unable to load invitations. Check your connection and try again.',
        )
      } finally {
        if (active) setLoading(false)
      }
    }

    void load()
    return () => {
      active = false
      controller.abort()
    }
  }, [enabled, departmentId, pendingOnly, statusFilter, search, offset, reloadTick])

  const reload = useCallback(() => {
    setReloadTick(tick => tick + 1)
  }, [])

  const changeStatusFilter = useCallback((next?: InvitationStatus) => {
    setStatusFilter(next)
    setOffset(0)
  }, [])

  const changeSearch = useCallback((next: string) => {
    setSearch(next)
    setOffset(0)
  }, [])

  const sendInvite = useCallback(
    async (email: string, role: InvitableRole): Promise<{ ok: boolean; error?: string }> => {
      if (inviting) return { ok: false, error: 'An invitation is already being sent.' }
      setInviting(true)
      setActionError('')
      setActionNotice('')
      try {
        const created = await createInvitation({ email, role, department_id: departmentId })
        if (departmentId && created.department_id !== departmentId) {
          throw new OrgApiError(403, 'Your department assignment has changed. Refresh the page.')
        }
        setOffset(0)
        setActionNotice(`Invitation sent to ${created.email} as ${orgRoleLabels[created.role]}.`)
        setReloadTick(tick => tick + 1)
        return { ok: true }
      } catch (failure) {
        return {
          ok: false,
          error:
            failure instanceof OrgApiError
              ? failure.message
              : 'Could not send invitation. Check your connection and try again.',
        }
      } finally {
        setInviting(false)
      }
    },
    [inviting, departmentId],
  )

  const handleResend = useCallback(
    async (invitationId: string, email: string) => {
      if (pendingId) return
      setPendingId(invitationId)
      setActionError('')
      setActionNotice('')
      try {
        const updated = await resendInvitation(invitationId)
        setItems(current =>
          current.map(item => (item.id === invitationId ? updated : item)),
        )
        setActionNotice(`Invitation resent to ${email}.`)
      } catch (failure) {
        setActionError(
          failure instanceof OrgApiError
            ? failure.message
            : 'Could not resend invitation. Please try again.',
        )
      } finally {
        setPendingId(null)
      }
    },
    [pendingId],
  )

  const handleRevoke = useCallback(
    async (invitationId: string, email: string) => {
      if (pendingId) return false
      setPendingId(invitationId)
      setActionError('')
      setActionNotice('')
      try {
        const updated = await revokeInvitation(invitationId)
        setItems(current =>
          current.map(item => (item.id === invitationId ? updated : item)),
        )
        setActionNotice(`Invitation for ${email} was revoked.`)
        return true
      } catch (failure) {
        setActionError(
          failure instanceof OrgApiError
            ? failure.message
            : 'Could not revoke invitation. Please try again.',
        )
        return false
      } finally {
        setPendingId(null)
      }
    },
    [pendingId],
  )

  return {
    items,
    memberNames,
    total,
    limit: ORG_PAGE_SIZE,
    offset,
    statusFilter,
    search,
    loading: enabled && loading,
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
  }
}
