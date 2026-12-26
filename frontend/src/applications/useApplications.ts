import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  ApplicationApiError,
  decideApplication,
  getApplicationDetail,
  listApplications,
  resendActivationEmail,
} from './api'
import {
  APPLICATION_PAGE_SIZE,
  type ApplicationDetail,
  type ApplicationRead,
  type ApplicationStatus,
  type ReviewDecision,
} from './types'

export function useApplicationsList() {
  const [statusFilter, setStatusFilter] = useState<ApplicationStatus | undefined>()
  const [search, setSearch] = useState('')
  const [offset, setOffset] = useState(0)
  const [items, setItems] = useState<ApplicationRead[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reloadTick, setReloadTick] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    async function load() {
      setLoading(true)
      setError('')
      try {
        const result = await listApplications({
          status: statusFilter,
          limit: APPLICATION_PAGE_SIZE,
          offset,
          signal: controller.signal,
        })
        if (!active) return
        setItems(result.items)
        setTotal(result.total)
      } catch (failure) {
        if (!active || controller.signal.aborted) return
        setError(
          failure instanceof ApplicationApiError
            ? failure.message
            : 'Unable to load applications. Check your connection and try again.',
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
  }, [statusFilter, offset, reloadTick])

  const changeStatus = useCallback((next?: ApplicationStatus) => {
    setStatusFilter(next)
    setOffset(0)
  }, [])

  const reload = useCallback(() => {
    setReloadTick(tick => tick + 1)
  }, [])

  // The backend list endpoint supports status/limit/offset only; filter loaded rows client-side.
  const filteredItems = useMemo(() => {
    const query = search.trim().toLowerCase()
    if (!query) return items
    return items.filter(item =>
      [
        item.company_name,
        item.business_email,
        item.owner_full_name,
        item.owner_email,
        item.industry ?? '',
        item.country ?? '',
        item.id,
      ].some(field => field.toLowerCase().includes(query)),
    )
  }, [items, search])

  return {
    items: filteredItems,
    loadedCount: items.length,
    total,
    limit: APPLICATION_PAGE_SIZE,
    offset,
    statusFilter,
    search,
    loading,
    error,
    setSearch,
    setOffset,
    changeStatus,
    reload,
  }
}

export function useApplicationDetail(applicationId: string) {
  const [detail, setDetail] = useState<ApplicationDetail | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [actionError, setActionError] = useState('')
  const [actionNotice, setActionNotice] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [resending, setResending] = useState(false)
  const [reloadTick, setReloadTick] = useState(0)

  const reload = useCallback(() => {
    setReloadTick(tick => tick + 1)
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    let active = true

    async function load() {
      setLoading(true)
      setError('')
      try {
        const result = await getApplicationDetail(applicationId, controller.signal)
        if (!active) return
        setDetail(result)
      } catch (failure) {
        if (!active || controller.signal.aborted) return
        setError(
          failure instanceof ApplicationApiError
            ? failure.message
            : 'Unable to load application details. Check your connection and try again.',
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
  }, [applicationId, reloadTick])

  const submitDecision = useCallback(
    async (decision: ReviewDecision, reviewerNote: string) => {
      if (submitting) return false
      setSubmitting(true)
      setActionError('')
      setActionNotice('')
      try {
        const note = reviewerNote.trim()
        await decideApplication(applicationId, {
          decision,
          reviewer_note: note ? note : undefined,
        })
        const refreshed = await getApplicationDetail(applicationId)
        setDetail(refreshed)
        setActionNotice(
          decision === 'APPROVE'
            ? 'Application approved. The workspace has been provisioned and activation email scheduled.'
            : 'Application rejected. Your review decision has been recorded.',
        )
        return true
      } catch (failure) {
        if (failure instanceof ApplicationApiError && failure.status === 409) {
          setActionError(
            'This application was already processed by another administrator. Showing the latest state.',
          )
          reload()
        } else {
          setActionError(
            failure instanceof ApplicationApiError
              ? failure.message
              : 'Could not submit your decision. Check your connection and try again.',
          )
        }
        return false
      } finally {
        setSubmitting(false)
      }
    },
    [applicationId, submitting, reload],
  )

  const triggerResend = useCallback(async () => {
    if (resending) return
    setResending(true)
    setActionError('')
    setActionNotice('')
    try {
      const result = await resendActivationEmail(applicationId)
      const refreshed = await getApplicationDetail(applicationId)
      setDetail(refreshed)
      setActionNotice(result.message)
    } catch (failure) {
      setActionError(
        failure instanceof ApplicationApiError
          ? failure.message
          : 'Could not resend the activation email. Check your connection and try again.',
      )
      if (failure instanceof ApplicationApiError && failure.status === 409) {
        reload()
      }
    } finally {
      setResending(false)
    }
  }, [applicationId, resending, reload])

  return {
    detail,
    loading,
    error,
    actionError,
    actionNotice,
    submitting,
    resending,
    reload,
    submitDecision,
    triggerResend,
    clearActionError: () => setActionError(''),
  }
}
