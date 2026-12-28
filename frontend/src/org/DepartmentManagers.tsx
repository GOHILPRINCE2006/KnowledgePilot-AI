import { useEffect, useRef, useState } from 'react'
import { ConfirmModal } from '../components/ConfirmModal'
import {
  assignDepartmentManagers, departmentError, listDepartmentManagers, removeDepartmentManager,
  type Department, type DepartmentManager,
} from './departmentApi'

type Action = { kind: 'assign' } | { kind: 'remove'; manager: DepartmentManager }

export function DepartmentManagers({ department, owner, onChanged }: {
  department: Department
  owner: boolean
  onChanged: () => void
}) {
  const [managers, setManagers] = useState<DepartmentManager[]>()
  const [action, setAction] = useState<Action>()
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    listDepartmentManagers(department, controller.signal)
      .then(items => { if (!controller.signal.aborted) setManagers(items) })
      .catch(failure => { if (!controller.signal.aborted) setError(departmentError(failure)) })
    return () => controller.abort()
  }, [department])

  function saved(message: string) {
    setAction(undefined)
    setManagers(undefined)
    setNotice(message)
    onChanged()
  }

  return (
    <section aria-label="Department managers" className="mb-5 grid gap-3 border-y border-line py-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3>Department managers</h3>
        {owner && department.is_active && managers && (
          <button className="button-secondary" onClick={() => setAction({ kind: 'assign' })}>Assign Manager</button>
        )}
      </div>
      {notice && <p role="status" className="notice-banner notice-success">{notice}</p>}
      {error ? <p role="alert" className="notice-banner notice-danger">{error}</p>
        : !managers ? <p role="status" className="text-muted">Loading managers…</p>
        : !managers.length ? <p className="text-muted">No managers assigned.</p>
        : (
          <ul className="grid gap-2">
            {managers.map(manager => (
              <li key={manager.membership_id} className="flex flex-wrap items-center justify-between gap-2">
                <div className="min-w-0 wrap-anywhere">
                  <p className="font-medium">{manager.full_name}</p>
                  {owner && <p className="text-sm text-muted">{manager.email}</p>}
                </div>
                {owner && (
                  <button className="text-link text-red-700" aria-label={'Remove ' + manager.full_name}
                    onClick={() => setAction({ kind: 'remove', manager })}>Remove</button>
                )}
              </li>
            ))}
          </ul>
        )}
      {owner && action && <ManagerDialog department={department} action={action}
        onClose={() => setAction(undefined)} onSaved={saved} />}
    </section>
  )
}

function ManagerDialog({ department, action, onClose, onSaved }: {
  department: Department
  action: Action
  onClose: () => void
  onSaved: (message: string) => void
}) {
  const [available, setAvailable] = useState<DepartmentManager[]>()
  const [selected, setSelected] = useState<string[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef(false)
  const removing = action.kind === 'remove' ? action.manager : undefined

  useEffect(() => {
    if (removing) return
    const controller = new AbortController()
    listDepartmentManagers(department, controller.signal, true)
      .then(items => { if (!controller.signal.aborted) setAvailable(items) })
      .catch(failure => { if (!controller.signal.aborted) setError(departmentError(failure)) })
    return () => controller.abort()
  }, [department, removing])

  async function submit() {
    if (pending.current || (!removing && !selected.length)) return
    pending.current = true
    setBusy(true)
    setError('')
    try {
      if (removing) {
        await removeDepartmentManager(department, removing.membership_id)
        onSaved(removing.full_name + ' was removed from this department.')
      } else {
        await assignDepartmentManagers(department, selected)
        onSaved(selected.length === 1 ? 'Manager assigned.' : selected.length + ' managers assigned.')
      }
    } catch (failure) {
      pending.current = false
      setBusy(false)
      setError(departmentError(failure))
    }
  }

  return (
    <ConfirmModal open busy={busy} onCancel={onClose} onConfirm={submit}
      title={removing ? 'Remove manager?' : 'Assign managers'}
      description={removing
        ? `Remove ${removing.full_name} from ${department.name}? Their organization role and account will not change.`
        : `Select unassigned organization Managers for ${department.name}. Each Manager can manage one department.`}
      confirmTone={removing ? 'danger' : 'primary'}
      confirmDisabled={!removing && !selected.length}
      confirmLabel={busy ? 'Saving…' : removing ? 'Remove manager' : 'Assign selected'}>
      {!removing && !available && !error && <p role="status">Loading available managers…</p>}
      {available && !available.length && <p>No unassigned managers available.</p>}
      {available && (
        <div className="max-h-64 divide-y divide-line overflow-y-auto">
          {available.map(manager => (
            <label key={manager.membership_id} className="flex cursor-pointer items-center gap-3 py-3">
              <input type="checkbox" disabled={busy} checked={selected.includes(manager.membership_id)}
                onChange={event => setSelected(event.target.checked
                  ? [...selected, manager.membership_id]
                  : selected.filter(id => id !== manager.membership_id))} />
              <span className="min-w-0 wrap-anywhere">
                <span className="block font-medium">{manager.full_name}</span>
                <span className="text-sm text-muted">{manager.email}</span>
              </span>
            </label>
          ))}
        </div>
      )}
      {error && <p role="alert" className="notice-banner notice-danger mt-3">{error}</p>}
    </ConfirmModal>
  )
}
