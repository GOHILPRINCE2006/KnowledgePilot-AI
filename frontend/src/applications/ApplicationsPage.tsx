import { Icon } from '../workspace/Icon'
import { StatusBadge } from '../components/StatusBadge'
import { Skeleton } from '../components/Skeleton'
import { applicationStatusBadge, formatDateTime } from './api'
import type { ApplicationStatus } from './types'
import { useApplicationsList } from './useApplications'

const STATUS_TABS: Array<{ label: string; value?: ApplicationStatus }> = [
  { label: 'All' },
  { label: 'Pending', value: 'PENDING' },
  { label: 'Approved', value: 'APPROVED' },
  { label: 'Rejected', value: 'REJECTED' },
]

function TableSkeleton() {
  return (
    <div className="divide-y divide-line" aria-label="Loading applications" role="status">
      {Array.from({ length: 5 }).map((_, index) => (
        <div key={index} className="grid grid-cols-1 gap-3 px-5 py-4 md:grid-cols-5 md:items-center">
          <div className="space-y-2 md:col-span-2">
            <Skeleton className="h-4 w-48" />
            <Skeleton className="h-3 w-36" />
          </div>
          <Skeleton className="h-4 w-32" />
          <Skeleton className="h-5 w-20 rounded-full" />
          <Skeleton className="h-4 w-24 md:justify-self-end" />
        </div>
      ))}
    </div>
  )
}

export function ApplicationsPage({ onSelect }: { onSelect: (id: string) => void }) {
  const {
    items,
    loadedCount,
    total,
    limit,
    offset,
    statusFilter,
    search,
    loading,
    error,
    setSearch,
    setOffset,
    changeStatus,
    reload,
  } = useApplicationsList()

  const rangeStart = total === 0 ? 0 : offset + 1
  const rangeEnd = Math.min(offset + loadedCount, total)
  const hasPrev = offset > 0
  const hasNext = offset + limit < total
  const searchActive = Boolean(search.trim())

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1>Company applications</h1>
          <p className="mt-1.5 text-muted">
            Review incoming workspace registration requests, approve provisioning, or record rejections.
          </p>
        </div>
        <button
          type="button"
          className="button-secondary"
          onClick={reload}
          disabled={loading}
        >
          <Icon name="refresh" size={16} />
          Refresh
        </button>
      </div>

      <section className="card overflow-hidden" aria-label="Applications list">
        <div className="flex flex-col gap-3 border-b border-line p-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
          <div className="filter-tabs" role="group" aria-label="Filter applications by status">
            {STATUS_TABS.map(tab => (
              <button
                key={tab.label}
                type="button"
                className="filter-tab"
                aria-pressed={statusFilter === tab.value}
                onClick={() => changeStatus(tab.value)}
              >
                {tab.label}
              </button>
            ))}
          </div>
          <label className="toolbar-search">
            <Icon name="search" size={17} />
            <input
              type="search"
              placeholder="Search company, owner, email…"
              aria-label="Search loaded applications"
              value={search}
              onChange={event => setSearch(event.target.value)}
            />
          </label>
        </div>

        {searchActive && total > loadedCount && !loading && (
          <p className="border-b border-line bg-selected/60 px-5 py-2 text-xs text-muted">
            Filtering the {loadedCount} applications on this page. Use status filters or pagination to check remaining records ({total} total).
          </p>
        )}

        {error ? (
          <div className="empty-state" role="alert">
            <span className="tile bg-red-50 text-red-700">
              <Icon name="alert" size={24} />
            </span>
            <h2>Unable to load applications</h2>
            <p>{error}</p>
            <button type="button" className="button mt-5" onClick={reload}>
              Try again
            </button>
          </div>
        ) : loading ? (
          <TableSkeleton />
        ) : items.length === 0 ? (
          <div className="empty-state">
            <span className="tile">
              <Icon name="inbox" size={24} />
            </span>
            <h2>No applications found</h2>
            <p>
              {searchActive || statusFilter
                ? 'Try clearing your search or choosing a different status filter.'
                : 'New company registration requests will appear here.'}
            </p>
            {(searchActive || statusFilter) && (
              <button
                type="button"
                className="button-secondary mt-5"
                onClick={() => {
                  setSearch('')
                  changeStatus(undefined)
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
                    <th scope="col">Company</th>
                    <th scope="col">Initial Owner</th>
                    <th scope="col">Status</th>
                    <th scope="col">Submitted</th>
                    <th scope="col" className="text-right">
                      Action
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {items.map(app => {
                    const badge = applicationStatusBadge(app.status)
                    return (
                      <tr key={app.id}>
                        <td>
                          <a
                            href={`/platform/applications/${app.id}`}
                            className="font-semibold text-ink hover:text-primary"
                            onClick={event => {
                              if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
                              event.preventDefault()
                              onSelect(app.id)
                            }}
                          >
                            {app.company_name}
                          </a>
                          <div className="mt-0.5 text-xs text-muted">{app.business_email}</div>
                        </td>
                        <td>
                          <div className="font-medium text-ink">{app.owner_full_name}</div>
                          <div className="mt-0.5 text-xs text-muted">{app.owner_email}</div>
                        </td>
                        <td>
                          <StatusBadge label={badge.label} tone={badge.tone} />
                        </td>
                        <td className="whitespace-nowrap text-muted">
                          {formatDateTime(app.created_at)}
                        </td>
                        <td className="text-right">
                          <a
                            href={`/platform/applications/${app.id}`}
                            className="text-link text-sm"
                            onClick={event => {
                              if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
                              event.preventDefault()
                              onSelect(app.id)
                            }}
                          >
                            Review
                            <Icon name="arrow" size={15} />
                          </a>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>

            <div className="apps-mobile-list">
              {items.map(app => {
                const badge = applicationStatusBadge(app.status)
                return (
                  <a
                    key={app.id}
                    href={`/platform/applications/${app.id}`}
                    className="apps-mobile-item"
                    onClick={event => {
                      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return
                      event.preventDefault()
                      onSelect(app.id)
                    }}
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div className="min-w-0">
                        <p className="truncate font-semibold text-ink">{app.company_name}</p>
                        <p className="truncate text-xs text-muted">{app.business_email}</p>
                      </div>
                      <StatusBadge label={badge.label} tone={badge.tone} />
                    </div>
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
                      <span>{app.owner_full_name}</span>
                      <span>{formatDateTime(app.created_at)}</span>
                    </div>
                  </a>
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
    </div>
  )
}
