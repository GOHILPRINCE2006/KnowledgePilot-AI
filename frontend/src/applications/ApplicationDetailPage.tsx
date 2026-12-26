import { useState } from 'react'
import { Icon } from '../workspace/Icon'
import { ConfirmModal } from '../components/ConfirmModal'
import { Skeleton } from '../components/Skeleton'
import { StatusBadge, type BadgeTone } from '../components/StatusBadge'
import { applicationStatusBadge, formatDateTime, formatRoleLabel } from './api'
import type { EmailStatus, ReviewDecision } from './types'
import { useApplicationDetail } from './useApplications'

function safeHttpUrl(raw: string | null): string | null {
  if (!raw) return null
  try {
    const parsed = new URL(raw)
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') return parsed.href
  } catch {
    return null
  }
  return null
}

function emailBadge(status: EmailStatus | null): { label: string; tone: BadgeTone } {
  if (status === 'SENT') return { label: 'Sent', tone: 'approved' }
  if (status === 'FAILED') return { label: 'Failed', tone: 'rejected' }
  if (status === 'PENDING') return { label: 'Pending delivery', tone: 'pending' }
  return { label: 'Not sent', tone: 'neutral' }
}

function DetailSkeleton() {
  return (
    <div className="grid gap-6" role="status" aria-label="Loading application details">
      <div className="flex items-center justify-between">
        <div className="space-y-2">
          <Skeleton className="h-8 w-64" />
          <Skeleton className="h-4 w-44" />
        </div>
        <div className="flex gap-2">
          <Skeleton className="h-10 w-24" />
          <Skeleton className="h-10 w-24" />
        </div>
      </div>
      <div className="detail-grid">
        <div className="card space-y-4 p-6">
          <Skeleton className="h-5 w-40" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-4 w-2/3" />
        </div>
        <div className="card space-y-4 p-6">
          <Skeleton className="h-5 w-40" />
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-3/4" />
        </div>
      </div>
    </div>
  )
}

export function ApplicationDetailPage({
  applicationId,
  onBack,
}: {
  applicationId: string
  onBack: () => void
}) {
  const {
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
    clearActionError,
  } = useApplicationDetail(applicationId)

  const [pendingDecision, setPendingDecision] = useState<ReviewDecision | null>(null)
  const [reviewerNote, setReviewerNote] = useState('')
  const [noteError, setNoteError] = useState('')

  function openDecision(decision: ReviewDecision) {
    clearActionError()
    setReviewerNote('')
    setNoteError('')
    setPendingDecision(decision)
  }

  async function confirmDecision() {
    if (!pendingDecision) return
    if (pendingDecision === 'REJECT' && !reviewerNote.trim()) {
      setNoteError('Provide a brief reason for rejecting this application.')
      return
    }
    const ok = await submitDecision(pendingDecision, reviewerNote)
    if (ok) {
      setPendingDecision(null)
      setReviewerNote('')
      setNoteError('')
    } else {
      setPendingDecision(null)
    }
  }

  if (loading) return <DetailSkeleton />

  if (error || !detail) {
    return (
      <div className="grid gap-5">
        <button type="button" className="text-link w-fit" onClick={onBack}>
          <Icon name="arrowLeft" size={16} />
          Back to applications
        </button>
        <section className="card empty-state" role="alert">
          <span className="tile bg-red-50 text-red-700">
            <Icon name="alert" size={24} />
          </span>
          <h2>Unable to load application</h2>
          <p>{error || 'The requested application could not be found.'}</p>
          <button type="button" className="button mt-5" onClick={reload}>
            Try again
          </button>
        </section>
      </div>
    )
  }

  const badge = applicationStatusBadge(detail.status)
  const isPending = detail.status === 'PENDING'
  const isApproved = detail.status === 'APPROVED'
  const isRejected = detail.status === 'REJECTED'
  const websiteHref = safeHttpUrl(detail.website)
  const deliveryBadge = emailBadge(detail.email_status)

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button type="button" className="text-link" onClick={onBack}>
          <Icon name="arrowLeft" size={16} />
          Back to applications
        </button>
        <button type="button" className="button-secondary" onClick={reload} disabled={submitting || resending}>
          <Icon name="refresh" size={16} />
          Refresh
        </button>
      </div>

      <section className="card p-6">
        <div className="flex flex-col gap-5 lg:flex-row lg:items-center lg:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-3">
              <h1 className="truncate">{detail.company_name}</h1>
              <StatusBadge label={badge.label} tone={badge.tone} />
            </div>
            <p className="mt-2 font-mono text-xs wrap-anywhere text-muted">
              ID: {detail.id}
            </p>
            <p className="mt-1 text-sm text-muted">
              Submitted {formatDateTime(detail.created_at)}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              className="button-danger"
              disabled={!isPending || submitting}
              onClick={() => openDecision('REJECT')}
            >
              <Icon name="xCircle" size={17} />
              Reject
            </button>
            <button
              type="button"
              className="button-success"
              disabled={!isPending || submitting}
              onClick={() => openDecision('APPROVE')}
            >
              <Icon name="checkCircle" size={17} />
              Approve
            </button>
          </div>
        </div>
      </section>

      {actionNotice && (
        <div className="notice-banner notice-success" role="status">
          <Icon name="checkCircle" size={19} />
          <span>{actionNotice}</span>
        </div>
      )}

      {actionError && (
        <div className="notice-banner notice-danger" role="alert">
          <Icon name="alert" size={19} />
          <span>{actionError}</span>
        </div>
      )}

      {isApproved && (
        <div className="notice-banner notice-success" role="status">
          <Icon name="checkCircle" size={19} />
          <div>
            <p className="font-semibold">Application already approved</p>
            <p className="mt-0.5">
              Processed on {formatDateTime(detail.reviewed_at)}
              {detail.reviewer_platform_role
                ? ` by ${formatRoleLabel(detail.reviewer_platform_role)}`
                : ''}
              . Action buttons are disabled to prevent duplicate provisioning.
            </p>
          </div>
        </div>
      )}

      {isRejected && (
        <div className="notice-banner notice-danger" role="status">
          <Icon name="xCircle" size={19} />
          <div>
            <p className="font-semibold">Application rejected</p>
            <p className="mt-0.5">
              Processed on {formatDateTime(detail.reviewed_at)}
              {detail.reviewer_platform_role
                ? ` by ${formatRoleLabel(detail.reviewer_platform_role)}`
                : ''}
              .
            </p>
            <p className="mt-2 font-medium">
              Rejection reason: {detail.reviewer_note || 'No reason provided.'}
            </p>
          </div>
        </div>
      )}

      <div className="detail-grid">
        <section className="card overflow-hidden">
          <div className="card-header">
            <h2 className="flex items-center gap-2.5">
              <Icon name="building" size={18} />
              Company information
            </h2>
          </div>
          <dl className="detail-dl">
            <div>
              <dt>Company name</dt>
              <dd className="font-medium">{detail.company_name}</dd>
            </div>
            <div>
              <dt>Business email</dt>
              <dd>{detail.business_email}</dd>
            </div>
            <div>
              <dt>Website</dt>
              <dd>
                {websiteHref ? (
                  <a
                    href={websiteHref}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 text-primary hover:underline"
                  >
                    {detail.website}
                    <Icon name="external" size={14} />
                  </a>
                ) : (
                  detail.website || '—'
                )}
              </dd>
            </div>
            <div>
              <dt>Industry</dt>
              <dd>{detail.industry || '—'}</dd>
            </div>
            <div>
              <dt>Company size</dt>
              <dd>{detail.company_size || '—'}</dd>
            </div>
            <div>
              <dt>Country</dt>
              <dd>{detail.country || '—'}</dd>
            </div>
            <div className="sm:col-span-2">
              <dt>Business address</dt>
              <dd>{detail.business_address || '—'}</dd>
            </div>
            <div className="sm:col-span-2">
              <dt>Company description</dt>
              <dd className="leading-relaxed whitespace-pre-wrap">
                {detail.company_description || '—'}
              </dd>
            </div>
          </dl>
        </section>

        <div className="grid content-start gap-5">
          <section className="card overflow-hidden">
            <div className="card-header">
              <h2 className="flex items-center gap-2.5">
                <Icon name="user" size={18} />
                Initial owner information
              </h2>
            </div>
            <dl className="detail-dl">
              <div>
                <dt>Full name</dt>
                <dd className="font-medium">{detail.owner_full_name}</dd>
              </div>
              <div>
                <dt>Email address</dt>
                <dd>{detail.owner_email}</dd>
              </div>
              <div>
                <dt>Phone number</dt>
                <dd>{detail.owner_phone || '—'}</dd>
              </div>
              <div>
                <dt>Designation</dt>
                <dd>{detail.owner_designation || '—'}</dd>
              </div>
            </dl>
          </section>

          <section className="card overflow-hidden">
            <div className="card-header">
              <h2 className="flex items-center gap-2.5">
                <Icon name="shield" size={18} />
                Review status
              </h2>
            </div>
            <dl className="detail-dl">
              <div>
                <dt>Current status</dt>
                <dd>
                  <StatusBadge label={badge.label} tone={badge.tone} />
                </dd>
              </div>
              <div>
                <dt>Submitted at</dt>
                <dd>{formatDateTime(detail.created_at)}</dd>
              </div>
              <div>
                <dt>Reviewed at</dt>
                <dd>{formatDateTime(detail.reviewed_at)}</dd>
              </div>
              <div>
                <dt>Reviewer role</dt>
                <dd>{formatRoleLabel(detail.reviewer_platform_role)}</dd>
              </div>
              <div className="sm:col-span-2">
                <dt>Reviewer note</dt>
                <dd className="whitespace-pre-wrap">{detail.reviewer_note || '—'}</dd>
              </div>
              {detail.provisioned_organization_id && (
                <div className="sm:col-span-2">
                  <dt>Provisioned organization ID</dt>
                  <dd className="font-mono text-xs">{detail.provisioned_organization_id}</dd>
                </div>
              )}
            </dl>
          </section>
        </div>
      </div>

      {isApproved && (
        <section className="card overflow-hidden">
          <div className="card-header flex-wrap py-3">
            <h2 className="flex items-center gap-2.5">
              <Icon name="invitations" size={18} />
              Owner activation & email delivery
            </h2>
            {!detail.activated_at && (
              <button
                type="button"
                className="button-secondary min-h-9 px-3 text-xs"
                disabled={resending}
                onClick={triggerResend}
              >
                <Icon name="refresh" size={14} />
                {resending ? 'Scheduling…' : 'Resend activation email'}
              </button>
            )}
          </div>
          <dl className="detail-dl sm:grid-cols-3">
            <div>
              <dt>Email status</dt>
              <dd>
                <StatusBadge label={deliveryBadge.label} tone={deliveryBadge.tone} />
              </dd>
            </div>
            <div>
              <dt>Last sent at</dt>
              <dd>{formatDateTime(detail.email_sent_at)}</dd>
            </div>
            <div>
              <dt>Owner activated at</dt>
              <dd>
                {detail.activated_at ? (
                  <StatusBadge label={formatDateTime(detail.activated_at)} tone="approved" />
                ) : (
                  'Awaiting activation'
                )}
              </dd>
            </div>
          </dl>
        </section>
      )}

      <ConfirmModal
        open={pendingDecision !== null}
        title={
          pendingDecision === 'APPROVE'
            ? 'Approve company application?'
            : 'Reject company application?'
        }
        description={
          pendingDecision === 'APPROVE'
            ? `This provisions a workspace for ${detail.company_name} and sends an activation link to ${detail.owner_email}.`
            : `This marks ${detail.company_name}'s application as rejected. No workspace will be created.`
        }
        confirmLabel={
          submitting
            ? pendingDecision === 'APPROVE'
              ? 'Approving…'
              : 'Rejecting…'
            : pendingDecision === 'APPROVE'
              ? 'Confirm approval'
              : 'Confirm rejection'
        }
        confirmTone={pendingDecision === 'REJECT' ? 'danger' : 'primary'}
        busy={submitting}
        onCancel={() => {
          if (!submitting) {
            setPendingDecision(null)
            setNoteError('')
          }
        }}
        onConfirm={confirmDecision}
      >
        <label htmlFor="reviewer-note" className="mb-1.5 block text-sm font-medium">
          {pendingDecision === 'REJECT' ? (
            <>
              Rejection reason <span className="text-red-600">*</span>
            </>
          ) : (
            'Reviewer note (optional)'
          )}
        </label>
        <textarea
          id="reviewer-note"
          maxLength={1000}
          placeholder={
            pendingDecision === 'REJECT'
              ? 'Explain why this application is being rejected…'
              : 'Optional note recorded with this decision…'
          }
          value={reviewerNote}
          disabled={submitting}
          aria-invalid={Boolean(noteError)}
          onChange={event => {
            setReviewerNote(event.target.value)
            if (noteError) setNoteError('')
          }}
        />
        {noteError && (
          <p className="mt-1.5 text-sm text-red-700" role="alert">
            {noteError}
          </p>
        )}
      </ConfirmModal>
    </div>
  )
}
