import { useEffect, useRef, useState } from 'react'
import { formatDateTime } from '../applications/api'
import { ConfirmModal } from '../components/ConfirmModal'
import { StatusBadge } from '../components/StatusBadge'
import { Icon } from '../workspace/Icon'
import { orgRoleLabels, roleBadgeTone } from './api'
import {
  departmentError, listDepartmentMembers, removeDepartmentEmployee,
  type Department, type DepartmentMember, type DepartmentMemberPage,
} from './departmentApi'

export function DepartmentMembers({ department }: { department: Department }) {
  const [open, setOpen] = useState(false)
  return (
    <section className="mb-5 border-b border-line pb-4" aria-label="Department employees">
      <button className="flex w-full items-center justify-between gap-3 py-1 font-semibold"
        aria-expanded={open} onClick={() => setOpen(!open)}>
        Employees
        <span className={open ? 'rotate-180' : ''}><Icon name="down" size={16} /></span>
      </button>
      {open && <EmployeeList department={department} />}
    </section>
  )
}

function EmployeeList({ department }: { department: Department }) {
  const [page, setPage] = useState<DepartmentMemberPage>()
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [target, setTarget] = useState<DepartmentMember>()
  const [removeError, setRemoveError] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef(false)

  useEffect(() => {
    const controller = new AbortController()
    listDepartmentMembers(department, offset, controller.signal)
      .then(result => {
        if (controller.signal.aborted) return
        if (!result.items.length && offset > 0) {
          setOffset(Math.max(0, offset - result.limit))
          return
        }
        setPage(result)
      })
      .catch(failure => { if (!controller.signal.aborted) setError(departmentError(failure)) })
    return () => controller.abort()
  }, [department, offset, revision])

  function load(nextOffset: number) {
    setPage(undefined)
    setError('')
    setNotice('')
    setOffset(nextOffset)
    setRevision(value => value + 1)
  }

  async function remove() {
    if (!target || pending.current) return
    pending.current = true
    setBusy(true)
    setRemoveError('')
    try {
      await removeDepartmentEmployee(department, target.user_id)
      setTarget(undefined)
      load(page?.items.length === 1 ? Math.max(0, offset - page.limit) : offset)
      setNotice(`${target.full_name} was removed from ${department.name}.`)
    } catch (failure) {
      setRemoveError(departmentError(failure))
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  return (
    <div className="mt-3 grid min-w-0 gap-3">
      {notice && <p role="status" className="notice-banner notice-success wrap-anywhere">{notice}</p>}
      {error ? (
        <div className="notice-banner notice-danger" role="alert">
          {error}<button className="text-link" onClick={() => load(offset)}>Retry</button>
        </div>
      ) : !page ? <p role="status" className="text-muted">Loading employees…</p>
        : !page.total ? <p className="text-muted">No employees in this department.</p>
        : (
          <ul className="divide-y divide-line">
            {page.items.map(member => (
              <li key={member.user_id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="min-w-0 wrap-anywhere">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{member.full_name}</span>
                    <StatusBadge label={orgRoleLabels[member.role]} tone={roleBadgeTone(member.role)} />
                  </div>
                  <p className="mt-1 text-sm text-muted">{member.email}</p>
                  <p className="mt-1 text-xs text-muted">Joined department {formatDateTime(member.joined_at)}</p>
                </div>
                {member.role === 'MEMBER' && (
                  <button className="button-secondary text-red-700"
                    onClick={() => { setRemoveError(''); setTarget(member) }}>
                    Remove from Department
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      {page && page.total > page.limit && (
        <div className="pagination-bar">
          <span>{offset + 1}–{offset + page.items.length} of {page.total}</span>
          <button className="button-secondary" disabled={!offset}
            onClick={() => load(Math.max(0, offset - page.limit))}>Previous</button>
          <button className="button-secondary" disabled={offset + page.limit >= page.total}
            onClick={() => load(offset + page.limit)}>Next</button>
        </div>
      )}
      {target && (
        <ConfirmModal open busy={busy} title="Remove from department?"
          description={`Remove ${target.full_name} (${target.email}) from ${department.name}? Their organization account and other department memberships will stay intact.`}
          confirmLabel={busy ? 'Removing…' : 'Remove from Department'} confirmTone="danger"
          onConfirm={remove} onCancel={() => setTarget(undefined)}>
          {removeError && <p role="alert" className="notice-banner notice-danger">{removeError}</p>}
        </ConfirmModal>
      )}
    </div>
  )
}
