import { useEffect, useState } from 'react'
import { formatDateTime } from '../applications/api'
import { StatusBadge } from '../components/StatusBadge'
import { departmentError, getDepartment, type Department } from './departmentApi'
import type { DepartmentAction } from './DepartmentDialog'
import { DepartmentManagers } from './DepartmentManagers'
import { DepartmentInvitations } from './DepartmentInvitations'
import { DepartmentMembers } from './DepartmentMembers'

export function DepartmentStatus({ active }: { active: boolean }) {
  return <StatusBadge label={active ? 'Active' : 'Inactive'} tone={active ? 'approved' : 'neutral'} />
}

export function DepartmentDetails({ organizationId, departmentId, onAction, assignedManager }: {
  assignedManager: boolean
  organizationId: string
  departmentId: string
  onAction?: (action: DepartmentAction) => void
}) {
  const [department, setDepartment] = useState<Department>()
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    getDepartment(organizationId, departmentId, controller.signal)
      .then(item => { if (!controller.signal.aborted) setDepartment(item) })
      .catch(failure => { if (!controller.signal.aborted) setError(departmentError(failure)) })
    return () => controller.abort()
  }, [organizationId, departmentId, revision])

  if (error) return <p role="alert" className="notice-banner notice-danger">{error}</p>
  if (!department) return <p role="status" className="p-5 text-muted">Loading department details…</p>

  return (
    <section aria-label="Department details" className="border-t border-line bg-canvas p-5">
      <h2 className="text-xs font-semibold tracking-wide text-muted uppercase">Description</h2>
      <p className="mt-2 wrap-anywhere whitespace-pre-wrap text-muted">
        {department.description || 'No description provided.'}
      </p>
      <dl className="detail-dl px-0">
        <div><dt>Created</dt><dd>{formatDateTime(department.created_at)}</dd></div>
        <div><dt>Last updated</dt><dd>{formatDateTime(department.updated_at)}</dd></div>
      </dl>
      <DepartmentManagers department={department} owner={Boolean(onAction)}
        onChanged={() => setRevision(value => value + 1)} />
      {(onAction || (department.is_active && assignedManager)) && (
        <DepartmentMembers department={department} />
      )}
      {department.is_active && assignedManager && <DepartmentInvitations department={department} />}
      {onAction && (
        <div className="flex flex-wrap gap-2">
          <button className="button-secondary" onClick={() => onAction({ kind: 'edit', department })}>
            Edit department
          </button>
          {department.is_active && (
            <button className="button-secondary text-red-700" onClick={() => onAction({ kind: 'deactivate', department })}>
              Deactivate department
            </button>
          )}
        </div>
      )}
    </section>
  )
}
