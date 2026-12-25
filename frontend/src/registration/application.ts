import { apiRequest } from '../api'

export const companyFields = [
  { name: 'company_name', label: 'Company name', placeholder: 'Enter your company name', autoComplete: 'organization', required: true, maxLength: 150 },
  { name: 'business_email', label: 'Business email', placeholder: 'contact@company.com', type: 'email', autoComplete: 'section-company email', required: true },
  { name: 'website', label: 'Website', placeholder: 'https://company.com', type: 'url', autoComplete: 'url', maxLength: 255 },
  { name: 'industry', label: 'Industry', placeholder: 'e.g. Technology', maxLength: 100,
    suggestions: ['Technology', 'Financial services', 'Healthcare', 'Education', 'Manufacturing', 'Retail', 'Professional services'] },
  { name: 'company_size', label: 'Company size', placeholder: 'Number of employees', maxLength: 50,
    suggestions: ['1–10', '11–50', '51–200', '201–500', '501–1,000', '1,001–5,000', '5,001+'] },
  { name: 'country', label: 'Country', placeholder: 'Country name', autoComplete: 'country-name', maxLength: 100 },
  { name: 'business_address', label: 'Business address', placeholder: 'Street address, city, state, postal code', autoComplete: 'street-address', maxLength: 500, wide: true },
  { name: 'company_description', label: 'Company description', placeholder: 'Briefly describe what your company does', maxLength: 1000, wide: true },
] as const

export const ownerFields = [
  { name: 'owner_full_name', label: 'Full name', placeholder: 'Owner’s full name', autoComplete: 'section-owner name', required: true, maxLength: 150 },
  { name: 'owner_email', label: 'Email address', placeholder: 'owner@company.com', type: 'email', autoComplete: 'section-owner email', required: true },
  { name: 'owner_phone', label: 'Phone number', placeholder: 'Include country code', type: 'tel', autoComplete: 'section-owner tel', maxLength: 32 },
  { name: 'owner_designation', label: 'Designation', placeholder: 'e.g. Managing Director', autoComplete: 'section-owner organization-title', maxLength: 120 },
] as const

type Name = (typeof companyFields[number] | typeof ownerFields[number])['name']
export type Field = {
  name: Name
  label: string
  placeholder: string
  required?: boolean
  type?: 'email' | 'url' | 'tel'
  maxLength?: number
  autoComplete?: string
  suggestions?: readonly string[]
  wide?: boolean
}
const fields: Field[] = [...companyFields, ...ownerFields]
export type FieldErrors = Partial<Record<Name, string>>
type Application = Partial<Record<Name, string>>
export type Receipt = { id: string; status: 'PENDING'; message: string }

function validate(field: Field, value: string) {
  if (!value) return field.required ? 'This field is required.' : undefined
  if (field.maxLength && value.length > field.maxLength) return 'Use at most ' + field.maxLength + ' characters.'
  if (field.type === 'email') {
    if (!/^[^\s@.]+(?:\.[^\s@.]+)*@[^\s@.]+(?:\.[^\s@.]+)+$/.test(value)) return 'Enter a valid email address.'
  } else if (field.required && [...value].length < 2) {
    return 'Enter at least 2 characters.'
  }
  if (field.type === 'url') {
    if (!/^https?:\/\//i.test(value) || !URL.canParse(value)) return 'Enter a URL starting with https:// or http://.'
    if (new URL(value).href.length > 255) return 'Use a shorter website address.'
  }
  if (field.type === 'tel') {
    const digits = value.replace(/\D/g, '').length
    if (!/^\+?[0-9][0-9\s\-().]{5,30}$/.test(value) || digits < 7 || digits > 15) {
      return 'Start with a digit or + and include 7–15 digits.'
    }
  }
}

export function readApplication(form: HTMLFormElement) {
  const entries = new FormData(form)
  const payload: Application = {}
  const errors: FieldErrors = {}
  for (const field of fields) {
    const value = String(entries.get(field.name) ?? '').trim()
    const error = validate(field, value)
    if (error) errors[field.name] = error
    else if (value) payload[field.name] = field.type === 'email' ? value.toLowerCase() : value
  }
  return { payload, errors }
}

type Submission = { receipt: Receipt } | { error: string; fields?: FieldErrors }

export async function submitApplication(payload: Application): Promise<Submission> {
  let response: Response
  try {
    response = await apiRequest('/organization-applications', {
      method: 'POST',
      credentials: 'omit',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
  } catch {
    return { error: 'We couldn’t confirm submission. Check your connection and try again.' }
  }

  if (response.status === 409) {
    return { error: 'An application with this business or owner email is already awaiting review.' }
  }
  const data = await response.json().catch(() => null)
  if (response.status === 422) {
    const errors: FieldErrors = {}
    if (Array.isArray(data?.detail)) {
      for (const issue of data.detail) {
        const field = fields.find(item => item.name === issue?.loc?.[1])
        if (field) errors[field.name] = field.type === 'email'
          ? 'Enter a valid email address.'
          : 'Check this value and try again.'
      }
    }
    return { error: 'Please check the application details and try again.', fields: errors }
  }
  if (response.status === 201 && data?.status === 'PENDING' && typeof data.message === 'string'
      && typeof data.id === 'string' && /^[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}$/i.test(data.id)) {
    return { receipt: data }
  }
  return { error: 'We couldn’t confirm your application. Your details are still here. Please try again later.' }
}
