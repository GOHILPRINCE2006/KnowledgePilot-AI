export type ApplicationStatus = 'PENDING' | 'APPROVED' | 'REJECTED'
export type EmailStatus = 'PENDING' | 'SENT' | 'FAILED'
export type ReviewDecision = 'APPROVE' | 'REJECT'
export type ReviewerPlatformRole = 'SUPER_ADMIN' | 'ADMIN' | 'NONE'

export type ApplicationRead = {
  id: string
  company_name: string
  business_email: string
  website: string | null
  industry: string | null
  company_size: string | null
  country: string | null
  business_address: string | null
  company_description: string | null
  owner_full_name: string
  owner_email: string
  owner_phone: string | null
  owner_designation: string | null
  status: ApplicationStatus
  decision: ReviewDecision | null
  reviewed_by_id: string | null
  reviewer_platform_role: ReviewerPlatformRole | null
  reviewed_at: string | null
  reviewer_note: string | null
  provisioned_organization_id: string | null
  created_at: string
  updated_at: string
}

export type ApplicationDetail = ApplicationRead & {
  email_status: EmailStatus | null
  email_sent_at: string | null
  activated_at: string | null
}

export type ApplicationList = {
  items: ApplicationRead[]
  total: number
  limit: number
  offset: number
}

export type ReviewPayload = {
  decision: ReviewDecision
  reviewer_note?: string | null
}

export const APPLICATION_PAGE_SIZE = 20
