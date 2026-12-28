import { useRef, useState } from 'react'
import { ConfirmModal } from '../components/ConfirmModal'
import { departmentError, deactivateDepartment, saveDepartment, type Department } from './departmentApi'

export type DepartmentAction =
  | { kind: 'create' }
  | { kind: 'edit' | 'deactivate'; department: Department }

export function DepartmentDialog({ action, organizationId, onClose, onSaved }: {
  action: DepartmentAction
  organizationId: string
  onClose: () => void
  onSaved: (department: Department) => void
}) {
  const item = action.kind === 'create' ? undefined : action.department
  const deactivate = action.kind === 'deactivate'
  const [name, setName] = useState(item?.name ?? '')
  const [description, setDescription] = useState(item?.description ?? '')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef(false)

  async function submit() {
    if (pending.current) return
    if (!deactivate && !name.trim()) return setError('Enter a department name.')
    pending.current = true
    setBusy(true)
    setError('')
    try {
      const result = action.kind === 'deactivate'
        ? await deactivateDepartment(organizationId, action.department.id)
        : await saveDepartment(organizationId, {
            name: name.trim(), description: description.trim() || null,
          }, item?.id)
      onSaved(result)
    } catch (failure) {
      setError(departmentError(failure))
      pending.current = false
      setBusy(false)
    }
  }

  return (
    <ConfirmModal open busy={busy} onCancel={onClose} onConfirm={submit}
      title={deactivate ? 'Deactivate department?' : item ? 'Edit department' : 'Create department'}
      description={deactivate
        ? `“${item?.name}” will be marked inactive. Its details will be kept and its name will remain reserved.`
        : 'Department names must be unique within this organization.'}
      confirmTone={deactivate ? 'danger' : 'primary'}
      confirmLabel={busy ? 'Saving…' : deactivate ? 'Deactivate' : item ? 'Save changes' : 'Create department'}
    >
      {!deactivate && (
        <form className="grid gap-4" onSubmit={event => { event.preventDefault(); void submit() }}>
          <label className="grid gap-1.5 font-medium">
            Department name
            <input required maxLength={150} value={name} disabled={busy}
              onChange={event => setName(event.target.value)}
              className="h-11 min-w-0 rounded-control border border-slate-300 px-3.5 font-normal shadow-panel focus:border-primary focus:ring-3 focus:ring-blue-100" />
          </label>
          <label className="grid gap-1.5 font-medium">
            Description (optional)
            <textarea maxLength={1000} value={description} disabled={busy}
              className="font-normal" onChange={event => setDescription(event.target.value)} />
          </label>
        </form>
      )}
      {error && <p role="alert" className="notice-banner notice-danger mt-4">{error}</p>}
    </ConfirmModal>
  )
}
