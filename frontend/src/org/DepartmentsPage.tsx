import { useEffect, useState } from 'react'
import type { Session } from '../auth/api'
import { Skeleton } from '../components/Skeleton'
import { Icon } from '../workspace/Icon'
import { departmentError, listDepartments, type Department, type DepartmentList } from './departmentApi'
import { DepartmentDetails, DepartmentStatus } from './DepartmentDetails'
import { DepartmentDialog, type DepartmentAction } from './DepartmentDialog'

type OrgSession = Extract<Session, { context: 'org' }>

export function DepartmentsPage({ session }: { session: OrgSession }) {
  // A context change must discard the previous list, expanded details and drafts together.
  const key = [session.organizationId, session.membership.id, session.membership.role,
    session.membership.managedDepartmentId].join(':')
  return <DepartmentDirectory key={key} session={session} />
}

function DepartmentDirectory({ session }: { session: OrgSession }) {
  const { organizationId } = session
  const owner = session.membership.role === 'OWNER'
  const [page, setPage] = useState<DepartmentList>()
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [expanded, setExpanded] = useState<string>()
  const [action, setAction] = useState<DepartmentAction>()

  useEffect(() => {
    const controller = new AbortController()
    listDepartments(organizationId, offset, controller.signal)
      .then(result => { if (!controller.signal.aborted) setPage(result) })
      .catch(failure => { if (!controller.signal.aborted) setError(departmentError(failure)) })
    return () => controller.abort()
  }, [organizationId, offset, revision])

  function load(nextOffset: number) {
    setExpanded(undefined)
    setPage(undefined)
    setError('')
    setNotice('')
    setOffset(nextOffset)
    setRevision(value => value + 1)
  }

  function saved(item: Department) {
    const verb = action?.kind === 'create' ? 'created' : action?.kind === 'edit' ? 'updated' : 'deactivated'
    setAction(undefined)
    if (action?.kind === 'create') {
      load(0)
    } else {
      setExpanded(undefined)
      setPage(current => current && ({
        ...current, items: current.items.map(row => row.id === item.id ? item : row),
      }))
    }
    setNotice(`${item.name} was ${verb}.`)
  }

  return (
    <div className="grid min-w-0 gap-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1>Departments</h1>
          <p className="mt-1.5 wrap-anywhere text-muted">Department directory for {session.organization}.</p>
        </div>
        <div className="flex flex-wrap gap-2.5">
          <button className="button-secondary" disabled={!page && !error} onClick={() => load(offset)}>
            <Icon name="refresh" size={16} /> Refresh
          </button>
          {owner && (
            <button className="button" disabled={!page} onClick={() => setAction({ kind: 'create' })}>
              <Icon name="plus" size={16} /> Create department
            </button>
          )}
        </div>
      </div>
      {notice && <p role="status" className="notice-banner notice-success wrap-anywhere">{notice}</p>}
      <section className="card min-w-0 overflow-hidden" aria-label="Organization departments">
        {error ? (
          <div className="empty-state" role="alert">
            <h2>Could not load departments</h2><p>{error}</p>
            <button className="button-secondary mt-4" onClick={() => load(offset)}>Try again</button>
          </div>
        ) : !page ? (
          <div role="status" aria-label="Loading departments" className="grid gap-5 p-5">
            {[1, 2, 3].map(n => <Skeleton key={n} className="h-12" />)}
          </div>
        ) : page.total === 0 ? (
          <div className="empty-state">
            <Icon name="departments" size={28} />
            <h2>No departments yet</h2>
            <p>{owner ? 'Create your first department to get started.' : 'Departments will appear here when an Owner creates them.'}</p>
          </div>
        ) : (
          <>
            <ul className="divide-y divide-line">
              {page.items.map(item => (
                <li key={item.id}>
                  <button className="flex w-full items-center gap-3 p-4 text-left hover:bg-slate-50 sm:p-5"
                    aria-expanded={expanded === item.id}
                    onClick={() => setExpanded(expanded === item.id ? undefined : item.id)}>
                    <span className="min-w-0 flex-1">
                      <span className="block wrap-anywhere font-semibold">{item.name}</span>
                      {expanded !== item.id && item.description && (
                        <span className="mt-1 block truncate text-sm text-muted">{item.description}</span>
                      )}
                    </span>
                    <DepartmentStatus active={item.is_active} />
                    <span className={expanded === item.id ? 'rotate-180' : ''}><Icon name="down" size={16} /></span>
                  </button>
                  {expanded === item.id && (
                    <DepartmentDetails organizationId={organizationId} departmentId={item.id}
                      assignedManager={session.membership.role === 'ADMIN' && session.membership.managedDepartmentId === item.id}
                      onAction={owner ? setAction : undefined} />
                  )}
                </li>
              ))}
            </ul>
            <div className="pagination-bar">
              <span>{page.offset + 1}–{page.offset + page.items.length} of {page.total}</span>
              {page.total > page.limit && (
                <div className="flex gap-2">
                  <button className="button-secondary" disabled={!offset}
                    onClick={() => load(Math.max(0, offset - page.limit))}>Previous</button>
                  <button className="button-secondary" disabled={offset + page.limit >= page.total}
                    onClick={() => load(offset + page.limit)}>Next</button>
                </div>
              )}
            </div>
          </>
        )}
      </section>
      {owner && action && (
        <DepartmentDialog action={action} organizationId={organizationId}
          onClose={() => setAction(undefined)} onSaved={saved} />
      )}
    </div>
  )
}
