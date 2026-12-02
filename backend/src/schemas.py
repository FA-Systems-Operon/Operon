"""Pydantic models that define the JSON shape of API requests and responses."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, StrictStr, field_validator

from src.models import DocumentKind, JobStatus, ReviewStatus

# What the API user sends


class ClientIn(BaseModel):
    """Request body for creating a client."""

    name: str = Field(min_length=1, max_length=255)


# Returned — includes the server-generated id and timestamp


class ClientOut(BaseModel):
    """A client record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    created_at: datetime


class SourceDocumentOut(BaseModel):
    """Metadata returned for an uploaded document.

    storage_key is left out on purpose: where the file lives is an internal detail.
    """

    # Lets FastAPI build this directly from a SourceDocument database object.
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    client_id: uuid.UUID
    original_filename: str
    content_type: str
    size_bytes: int
    sha256: str
    kind: DocumentKind | None
    uploaded_at: datetime


class ExtractedTextOut(BaseModel):
    """Saved plain text returned after extraction or a text lookup."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    text: str
    extracted_at: datetime


class OnboardingJobIn(BaseModel):
    """Start a draft from a client's uploaded transcript and intake answers."""

    transcript_document_id: uuid.UUID
    intake_document_id: uuid.UUID


class OnboardingJobOut(BaseModel):
    """Status of an onboarding-agent run on one transcript/intake pair."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    client_id: uuid.UUID
    transcript_document_id: uuid.UUID
    intake_document_id: uuid.UUID
    status: JobStatus
    error: str | None
    result_version_id: uuid.UUID | None
    result_profile_id: uuid.UUID | None
    attempts: int
    next_attempt_at: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    # What the latest attempt's model calls used (#161).
    model_provider: str | None
    model_name: str | None
    prompt_version: str | None
    model_calls: int
    prompt_tokens: int | None
    output_tokens: int | None
    model_duration_ms: int | None


class ClientProfileOut(BaseModel):
    """A client profile record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    client_id: uuid.UUID
    created_at: datetime


class ClientProfileVersionOut(BaseModel):
    """A single immutable version of a client profile."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    client_profile_id: uuid.UUID
    version_number: int
    status: ReviewStatus
    data: dict
    created_at: datetime
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    rejection_reason: str | None = None
    rejected_at: datetime | None = None
    rejected_by: uuid.UUID | None = None


class ReviewInboxItemOut(BaseModel):
    """One profile draft awaiting review, with what the inbox shows at a glance."""

    model_config = ConfigDict(from_attributes=True)

    version_id: uuid.UUID
    client_profile_id: uuid.UUID
    version_number: int
    client_id: uuid.UUID
    client_name: str
    # When the draft version was saved, i.e. when it was generated.
    created_at: datetime
    status: ReviewStatus


class ReviewDraftOut(BaseModel):
    """One profile version opened for review, with the client's source documents."""

    version: ClientProfileVersionOut
    client: ClientOut
    documents: list[SourceDocumentOut]


class ReviewEditsIn(BaseModel):
    """Only field corrections; evidence and review metadata come from storage."""

    model_config = ConfigDict(extra="forbid")

    changes: dict[str, StrictStr | None]


REJECTION_REASON_MAX_LENGTH = 500


class ReviewRejectIn(BaseModel):
    """Why the reviewer is rejecting the draft; required, short and not blank."""

    model_config = ConfigDict(extra="forbid")

    reason: StrictStr

    @field_validator("reason")
    @classmethod
    def reason_is_short_and_not_blank(cls, reason: str) -> str:
        reason = reason.strip()
        if not reason:
            raise ValueError("A rejection reason is required")
        if len(reason) > REJECTION_REASON_MAX_LENGTH:
            raise ValueError(
                f"Keep the rejection reason to {REJECTION_REASON_MAX_LENGTH} characters"
            )
        return reason


class PlaybookOut(BaseModel):
    """A playbook record returned by the API."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    created_at: datetime


class PlaybookVersionOut(BaseModel):
    """A single immutable version of a playbook."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    playbook_id: uuid.UUID
    version_number: int
    status: ReviewStatus
    data: dict
    created_at: datetime
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None


class ApproveIn(BaseModel):
    """Who is approving. TODO: derive from the authenticated user once auth exists."""

    approved_by: uuid.UUID


class ProfileApprovalOut(BaseModel):
    """Result of approving a profile version, including what it made stale."""

    version: ClientProfileVersionOut
    newly_stale_artifact_version_ids: list[uuid.UUID]


class PlaybookApprovalOut(BaseModel):
    """Result of approving a playbook version, including what it made stale."""

    version: PlaybookVersionOut
    newly_stale_artifact_version_ids: list[uuid.UUID]


class ArtifactVersionCreate(BaseModel):
    """Body for a new artifact version; inputs must be the current approved ones."""

    client_profile_version_id: uuid.UUID
    playbook_version_id: uuid.UUID | None = None
    data: dict = Field(default_factory=dict)


class ArtifactCreate(ArtifactVersionCreate):
    """Body for creating a new artifact (and its first version)."""

    client_id: uuid.UUID
    kind: str = Field(min_length=1, max_length=50)


class ArtifactVersionOut(BaseModel):
    """One version of an artifact, with provenance and staleness info."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    artifact_id: uuid.UUID
    version_number: int
    status: ReviewStatus
    data: dict
    client_profile_version_id: uuid.UUID
    playbook_version_id: uuid.UUID | None
    created_at: datetime
    approved_by: uuid.UUID | None = None
    approved_at: datetime | None = None
    stale_at: datetime | None = None
    stale_reason: str | None = None


class AuditEventOut(BaseModel):
    """One recorded action, with names filled in so an admin can read it (#71)."""

    id: uuid.UUID
    created_at: datetime
    action: str
    actor_id: uuid.UUID
    actor_name: str
    actor_email: str
    target_user_id: uuid.UUID | None = None
    object_type: str
    object_id: uuid.UUID
    version_id: uuid.UUID | None
    # Filled in when the object can still be looked up; None otherwise.
    client_id: uuid.UUID | None
    client_name: str | None
    version_number: int | None
    document_filename: str | None


class AuditEventPageOut(BaseModel):
    """One page of the audit log, newest first."""

    items: list[AuditEventOut]
    # Pass as ?cursor= to get the next (older) page. None on the last page.
    next_cursor: str | None
