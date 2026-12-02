import { getCsrfToken, type AuthUser } from './auth'
import type { SourceLinkedDraft } from './components/draftSources'

export type Client = {
  id: string
  name: string
  created_at: string
}

export type DocumentKind = 'transcript' | 'intake'

export type SourceDocument = {
  id: string
  client_id: string
  original_filename: string
  content_type: string
  size_bytes: number
  sha256: string
  kind: DocumentKind | null
  uploaded_at: string
}

// One run of the Onboarding agent on a client's transcript and intake answers.
export type OnboardingJob = {
  id: string
  client_id: string
  transcript_document_id: string
  intake_document_id: string
  status: 'pending' | 'running' | 'succeeded' | 'failed'
  error: string | null
  // The draft it made, once succeeded. A link to the draft needs both IDs.
  result_version_id: string | null
  result_profile_id: string | null
  // How many runs have started; a pending job with attempts waits for a retry.
  attempts: number
  created_at: string
  started_at: string | null
  finished_at: string | null
}

// A profile draft waiting for a reviewer. One per profile, so a client can appear twice.
export type ReviewInboxItem = {
  version_id: string
  client_profile_id: string
  version_number: number
  client_id: string
  client_name: string
  // When the draft was generated (saved).
  created_at: string
  status: 'draft' | 'in_review'
}

export type ReviewStatus = 'draft' | 'in_review' | 'approved' | 'rejected' | 'stale'

// One saved version of a client profile. Generated drafts keep the agent's output in data.
export type ProfileVersion = {
  id: string
  client_profile_id: string
  version_number: number
  status: ReviewStatus
  data: Partial<SourceLinkedDraft>
  created_at: string
  approved_by: string | null
  approved_at: string | null
  // Set when a reviewer rejected the draft (#63).
  rejection_reason?: string | null
  rejected_at?: string | null
  rejected_by?: string | null
}

// What approving returns: the new approved version and any outputs it made stale.
export type ProfileApproval = {
  version: ProfileVersion
  newly_stale_artifact_version_ids: string[]
}

// Everything the review page needs to open one draft, in one call (#57).
export type ReviewDraft = {
  version: ProfileVersion
  client: Client
  // The client's source documents, to name the file each quote came from.
  documents: SourceDocument[]
}

// A response the API answered with an error status (as opposed to no answer at all).
export class ApiError extends Error {
  status: number
  detail: string | undefined

  constructor(status: number, detail: string | undefined) {
    super(detail ?? `Request failed with status ${status}`)
    this.status = status
    this.detail = detail
  }
}

// FastAPI puts the reason in "detail". It is a plain string for errors we raise,
// and a list for automatic validation errors, which we don't show as-is.
async function readDetail(response: Response): Promise<string | undefined> {
  try {
    const body = await response.json()
    return typeof body.detail === 'string' ? body.detail : undefined
  } catch {
    return undefined
  }
}

export async function listClients(): Promise<Client[]> {
  const response = await fetch('/api/v1/clients')
  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response))
  }
  return response.json()
}

// Retrieve a specific client by ID.
export async function getClient(clientId: string): Promise<Client> {
  const response = await fetch(
    `/api/v1/clients/${encodeURIComponent(clientId)}`,
  )

  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response))
  }

  return response.json()
}

// Retrieve the source documents belonging to a client.
export async function listClientDocuments(
  clientId: string,
): Promise<SourceDocument[]> {
  const response = await fetch(
    `/api/v1/clients/${encodeURIComponent(clientId)}/documents`,
  )

  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response))
  }

  return response.json()
}

// Retrieve the version history of a client profile.
export async function listProfileVersions(
  profileId: string,
): Promise<ProfileVersion[]> {
  const response = await fetch(
    `/api/v1/client-profiles/${encodeURIComponent(profileId)}/versions`,
  )

  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response))
  }

  return response.json()
}

export async function listClientProfileVersions(
  clientId: string,
): Promise<ProfileVersion[]> {
  const response = await fetch(
    `/api/v1/clients/${encodeURIComponent(clientId)}/profile-versions`,
  )

  if (!response.ok) {
    throw new ApiError(
      response.status,
      await readDetail(response),
    )
  }

  return response.json()
}

// Newest first, as the API sends them.
export async function listReviews(): Promise<ReviewInboxItem[]> {
  const response = await fetch('/api/v1/reviews')
  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response))
  }
  return response.json()
}

export async function getReviewDraft(profileId: string, versionId: string): Promise<ReviewDraft> {
  const response = await fetch(
    `/api/v1/reviews/profiles/${encodeURIComponent(profileId)}/versions/${encodeURIComponent(versionId)}`,
  )
  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response))
  }
  return response.json()
}

// Changing a draft needs the signed-in session and the CSRF token (#62).
function signedInPost(body?: unknown): RequestInit {
  return {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': getCsrfToken() },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  }
}

const reviewVersionUrl = (profileId: string, versionId: string) =>
  `/api/v1/reviews/profiles/${encodeURIComponent(profileId)}/versions/${encodeURIComponent(versionId)}`

export async function saveReviewEdits(
  profileId: string, versionId: string, changes: Record<string, string | null>,
): Promise<ProfileVersion> {
  const response = await fetch(`${reviewVersionUrl(profileId, versionId)}/edits`, signedInPost({ changes }))
  if (!response.ok) throw new ApiError(response.status, await readDetail(response))
  return response.json()
}

// Must match REJECTION_REASON_MAX_LENGTH in backend/src/schemas.py.
export const REJECTION_REASON_MAX_LENGTH = 500

// Marks the draft rejected with the reviewer's reason. No approved version is created.
export async function rejectReviewDraft(
  profileId: string, versionId: string, reason: string,
): Promise<ProfileVersion> {
  const response = await fetch(`${reviewVersionUrl(profileId, versionId)}/reject`, signedInPost({ reason }))
  if (!response.ok) throw new ApiError(response.status, await readDetail(response))
  return response.json()
}

// Saves the loaded draft as a new approved version. 409 means it is no longer the latest.
export async function approveReviewDraft(profileId: string, versionId: string): Promise<ProfileApproval> {
  const response = await fetch(`${reviewVersionUrl(profileId, versionId)}/approve`, signedInPost())
  if (!response.ok) throw new ApiError(response.status, await readDetail(response))
  return response.json()
}

// FormData is an empty box that can carry files over the internet. We can append files to it, and then send it in a POST request.
export async function uploadDocument(
  clientId: string,
  file: File,
  kind: DocumentKind,
): Promise<SourceDocument> {
  const body = new FormData()
  body.append('file', file)
  body.append('kind', kind)

  const response = await fetch(`/api/v1/clients/${encodeURIComponent(clientId)}/documents`, {
    method: 'POST',
    credentials: 'include',
    headers: { 'X-CSRF-Token': getCsrfToken() },
    body,
  })
  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response))
  }
  return response.json()
}

// Uploading only saves the files. This tells the backend to start the draft from
// both of them. Asking again for the same pair returns the same job.
export async function startOnboardingJob(
  clientId: string,
  transcriptDocumentId: string,
  intakeDocumentId: string,
): Promise<OnboardingJob> {
  const response = await fetch(`/api/v1/clients/${encodeURIComponent(clientId)}/onboarding-jobs`, signedInPost({
    transcript_document_id: transcriptDocumentId,
    intake_document_id: intakeDocumentId,
  }))
  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response))
  }
  return response.json()
}

// The job's current status, asked again and again while the draft is being made.
export async function getOnboardingJob(clientId: string, jobId: string): Promise<OnboardingJob> {
  const response = await fetch(
    `/api/v1/clients/${encodeURIComponent(clientId)}/onboarding-jobs/${encodeURIComponent(jobId)}`,
  )
  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response))
  }
  return response.json()
}

export type AuditAction =
  | 'upload'
  | 'job_started'
  | 'job_requeued'
  | 'draft_created'
  | 'edit'
  | 'approve'
  | 'reject'
  | 'client_access_granted'
  | 'client_access_revoked'

// One recorded action (#71). The names after object_id are filled in by the API when
// the object can still be found, and are null otherwise.
export type AuditEvent = {
  id: string
  created_at: string
  // A string, not AuditAction: an action added later must not break the page.
  action: string
  actor_id: string
  actor_name: string
  actor_email: string
  object_type: string
  object_id: string
  version_id: string | null
  client_id: string | null
  client_name: string | null
  version_number: number | null
  document_filename: string | null
}

export type AuditEventPage = {
  items: AuditEvent[]
  // Pass back to get the next, older page. Null on the last page.
  next_cursor: string | null
}

// Admins only. Newest first.
export async function listAuditEvents(cursor?: string | null): Promise<AuditEventPage> {
  const query = cursor ? `?${new URLSearchParams({ cursor })}` : ''
  const response = await fetch(`/api/v1/audit-events${query}`)
  if (!response.ok) {
    throw new ApiError(response.status, await readDetail(response))
  }
  return response.json()
}

// ---- Client access (#227). Admins only; the API refuses everyone else (#148). ----

// User and client IDs are UUIDs. Checking that before building the URL means a value
// from the page (a picker, a link) can only ever name one user or client, never another
// path such as "..", which encodeURIComponent leaves alone (SonarCloud S8476).
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

function checkedId(id: string): string {
  if (!UUID.test(id)) throw new Error('Not a valid ID.')
  return id
}

function userClientsUrl(userId: string, clientId?: string): string {
  const base = `/api/v1/users/${checkedId(userId)}/clients`
  return clientId === undefined ? base : `${base}/${checkedId(clientId)}`
}

// Every user, by email, for the admin's client access screen.
export async function listAccessUsers(): Promise<AuthUser[]> {
  const response = await fetch('/api/v1/users')
  if (!response.ok) throw new ApiError(response.status, await readDetail(response))
  return response.json()
}

// The clients this user has been given, by name. Empty when none.
export async function listUserClients(userId: string): Promise<Client[]> {
  const response = await fetch(userClientsUrl(userId))
  if (!response.ok) throw new ApiError(response.status, await readDetail(response))
  return response.json()
}

// Granting twice is harmless: the API keeps the one assignment and audits it once.
export async function grantClientAccess(userId: string, clientId: string): Promise<void> {
  const response = await fetch(userClientsUrl(userId, clientId), {
    method: 'PUT',
    credentials: 'include',
    headers: { 'X-CSRF-Token': getCsrfToken() },
  })
  if (!response.ok) throw new ApiError(response.status, await readDetail(response))
}

// Revoking twice is harmless too.
export async function revokeClientAccess(userId: string, clientId: string): Promise<void> {
  const response = await fetch(userClientsUrl(userId, clientId), {
    method: 'DELETE',
    credentials: 'include',
    headers: { 'X-CSRF-Token': getCsrfToken() },
  })
  if (!response.ok) throw new ApiError(response.status, await readDetail(response))
}
