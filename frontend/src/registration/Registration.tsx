import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Brand } from '../Brand'
import { Icon } from '../workspace/Icon'
import flight from '../auth/flight.svg'
import {
  companyFields, ownerFields, readApplication, submitApplication,
  type Field, type FieldErrors, type Receipt,
} from './application'
import './registration.css'

function Introduction() {
  return (
    <section className="registration-intro">
      <h1>Register your company</h1>
      <p>Request a private workspace for your organization’s knowledge.</p>
      <ol>
        <li>
          <span><Icon name="documents" /></span>
          <div><h2>Submit your application</h2><p>Tell us about your company and its first workspace owner.</p></div>
        </li>
        <li>
          <span><Icon name="shield" /></span>
          <div><h2>Administrator review</h2><p>A platform administrator will review your request before activation.</p></div>
        </li>
        <li>
          <span><Icon name="invitations" /></span>
          <div><h2>Owner activation</h2><p>If approved, the owner will receive activation instructions by email.</p></div>
        </li>
      </ol>
      <p className="compact-review">A platform administrator will review your request. If approved, the owner will receive activation instructions by email.</p>
      <img src={flight} alt="" />
    </section>
  )
}

function ApplicationField({ field, error, onEdit }: {
  field: Field
  error?: string
  onEdit: () => void
}) {
  const [length, setLength] = useState(0)
  const props = {
    name: field.name,
    id: field.name,
    required: field.required,
    placeholder: field.placeholder,
    maxLength: field.maxLength,
    autoComplete: field.autoComplete,
    'aria-invalid': Boolean(error),
    'aria-describedby': error ? field.name + '-error' : undefined,
    onInput: onEdit,
  }
  return (
    <div className={field.wide ? 'col-span-full' : ''}>
      <label htmlFor={field.name}>
        {field.label}{field.required && <span aria-hidden="true"> *</span>}
        {field.name === 'company_description' && <small>{length} / {field.maxLength}</small>}
      </label>
      {field.name === 'company_description' ? (
        <textarea {...props} rows={3} onChange={event => setLength(event.currentTarget.value.length)} />
      ) : (
        <input {...props} type={field.type ?? 'text'} list={field.suggestions ? field.name + '-options' : undefined} />
      )}
      {field.suggestions && (
        <datalist id={field.name + '-options'}>
          {field.suggestions.map(option => <option value={option} key={option} />)}
        </datalist>
      )}
      {error && <p id={field.name + '-error'} className="mt-1 text-sm text-red-700">{error}</p>}
    </div>
  )
}

function Confirmation({ receipt }: { receipt: Receipt }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    heading.current?.focus({ preventScroll: true })
    window.scrollTo(0, 0)
  }, [])

  return (
    <section className="card registration-receipt">
      <div className="mx-auto mb-5 grid size-14 place-items-center rounded-full bg-emerald-50 text-emerald-700">
        <svg aria-hidden="true" width="30" height="30" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
          <circle cx="12" cy="12" r="9" /><path d="m8 12 3 3 5-6" />
        </svg>
      </div>
      <h1 ref={heading} tabIndex={-1} className="outline-none">Application submitted successfully</h1>
      <p className="mt-3 text-base text-muted">Your application is awaiting review by a platform administrator.</p>
      <dl className="my-7 grid gap-4 rounded-xl border border-line bg-canvas p-5 text-left">
        <div>
          <dt className="mb-1 text-muted">Application reference ID</dt>
          <dd className="font-mono wrap-anywhere select-all">{receipt.id}</dd>
        </div>
        <div className="flex items-center justify-between border-t border-line pt-4">
          <dt className="text-muted">Status</dt>
          <dd className="rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold text-amber-900">{receipt.status}</dd>
        </div>
      </dl>
      <p className="leading-relaxed text-muted">Keep this reference for your records. If approved, the owner will receive an email with instructions to activate the workspace.</p>
      <a className="button mt-7 min-h-11" href="/">Back to KnowledgePilot AI <Icon name="arrow" size={17} /></a>
    </section>
  )
}

export function Registration() {
  const [receipt, setReceipt] = useState<Receipt>()
  const [errors, setErrors] = useState<FieldErrors>({})
  const [failure, setFailure] = useState('')
  const [busy, setBusy] = useState(false)
  const pending = useRef(false)
  const form = useRef<HTMLFormElement>(null)
  const alert = useRef<HTMLParagraphElement>(null)

  useEffect(() => {
    document.title = (receipt ? 'Application submitted' : 'Register your company') + ' · KnowledgePilot AI'
  }, [receipt])

  useEffect(() => {
    if (!failure || busy) return
    const firstInvalid = form.current?.querySelector<HTMLElement>('[aria-invalid="true"]')
    const target = firstInvalid ?? alert.current
    target?.focus()
    target?.scrollIntoView({ block: 'nearest' })
  }, [failure, busy, errors])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (pending.current) return
    const { payload, errors: invalid } = readApplication(event.currentTarget)
    setErrors(invalid)
    if (Object.keys(invalid).length) {
      setFailure('Please correct the highlighted fields before submitting.')
      return
    }
    pending.current = true
    setBusy(true)
    setFailure('')
    try {
      const result = await submitApplication(payload)
      if ('receipt' in result) setReceipt(result.receipt)
      else {
        setErrors(result.fields ?? {})
        setFailure(result.error)
      }
    } finally {
      pending.current = false
      setBusy(false)
    }
  }

  function renderField(field: Field) {
    return (
      <ApplicationField key={field.name} field={field} error={errors[field.name]} onEdit={() => {
        setFailure('')
        if (errors[field.name]) setErrors(current => ({ ...current, [field.name]: undefined }))
      }} />
    )
  }

  return (
    <>
      <header className="registration-bar">
        <div>
          <a className="brand flex items-center" href="/"><Brand /></a>
          <div className="flex items-center gap-3">
            <span className="hidden text-muted sm:inline">Already have a workspace?</span>
            <a className="text-link" href="/org/login">Sign in <Icon name="arrow" size={16} /></a>
          </div>
        </div>
      </header>
      <main className="registration">
        {receipt ? <Confirmation receipt={receipt} /> : (
          <>
            <Introduction />
            <form ref={form} className="card registration-form" method="post" noValidate onSubmit={submit} aria-busy={busy}>
              <fieldset disabled={busy}>
                <legend>
                  <span className="registration-heading"><Icon name="building" />Company information</span>
                  <span className="required-note"><span aria-hidden="true">*</span> Required fields</span>
                </legend>
                <div className="registration-fields">{companyFields.map(renderField)}</div>
              </fieldset>
              <fieldset disabled={busy}>
                <legend><span className="registration-heading"><Icon name="user" />Initial owner information</span></legend>
                <p className="mt-2 text-muted">This person will be the first owner of the workspace if approved.</p>
                <div className="registration-fields">{ownerFields.map(renderField)}</div>
              </fieldset>
              {failure && <p role="alert" tabIndex={-1} ref={alert} className="auth-error mt-5">{failure}</p>}
              <button type="submit" disabled={busy} className="button mt-7 min-h-12 w-full text-[.9375rem] font-semibold disabled:cursor-wait disabled:opacity-70">
                {busy ? 'Submitting application…' : 'Submit application'}
                {!busy && <Icon name="arrow" size={18} />}
              </button>
            </form>
          </>
        )}
      </main>
    </>
  )
}
