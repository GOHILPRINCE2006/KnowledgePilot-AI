import { useEffect, useId, useRef, type ReactNode } from 'react'
import { Icon } from '../workspace/Icon'

export function ConfirmModal({
  open,
  title,
  description,
  confirmLabel,
  confirmTone = 'primary',
  busy = false,
  confirmDisabled = false,
  onCancel,
  onConfirm,
  children,
}: {
  open: boolean
  title: string
  description: string
  confirmLabel: string
  confirmTone?: 'primary' | 'danger'
  busy?: boolean
  confirmDisabled?: boolean
  onCancel: () => void
  onConfirm: () => void
  children?: ReactNode
}) {
  const dialogRef = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const descId = useId()

  useEffect(() => {
    const dialog = dialogRef.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby={titleId}
      aria-describedby={descId}
      className="confirm-dialog"
      onCancel={event => {
        event.preventDefault()
        if (!busy) onCancel()
      }}
      onClick={event => {
        if (event.target === event.currentTarget && !busy) onCancel()
      }}
    >
      <div className="confirm-dialog-body">
        <div className="flex items-start justify-between gap-4">
          <div>
            <h2 id={titleId}>{title}</h2>
            <p id={descId} className="mt-1.5 text-muted">{description}</p>
          </div>
          <button
            type="button"
            className="icon-button -mt-1 -mr-1"
            aria-label="Close dialog"
            disabled={busy}
            onClick={onCancel}
          >
            <Icon name="close" size={18} />
          </button>
        </div>
        {children && <div className="mt-5">{children}</div>}
        <div className="mt-6 flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-end">
          <button
            type="button"
            className="button-secondary"
            disabled={busy}
            onClick={onCancel}
          >
            Cancel
          </button>
          <button
            type="button"
            className={confirmTone === 'danger' ? 'button-danger' : 'button'}
            disabled={busy || confirmDisabled}
            onClick={onConfirm}
          >
            {confirmLabel}
          </button>
        </div>
      </div>
    </dialog>
  )
}
