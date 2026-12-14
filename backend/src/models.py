"""Database tables for clients and the source documents uploaded for them."""

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    DDL,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
    inspect,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, MappedColumn, mapped_column, relationship

from src.db import Base


class ReviewStatus(str, enum.Enum):
    """Where a profile, playbook or artifact version is in the review process."""

    DRAFT = "draft"
    IN_REVIEW = "in_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    STALE = "stale"


def _status_column() -> MappedColumn[ReviewStatus]:
    """Same status column for every kind of version (stored as text, not a Postgres enum)."""
    return mapped_column(
        Enum(
            ReviewStatus,
            native_enum=False,
            length=20,
            values_callable=lambda e: [member.value for member in e],
        ),
        default=ReviewStatus.DRAFT,
        nullable=False,
        index=True,
    )


class DocumentKind(str, enum.Enum):
    """What a source document is, so agents and reviewers can tell sources apart."""

    TRANSCRIPT = "transcript"
    INTAKE = "intake"


class Client(Base):
    """A business client. Every source document belongs to exactly one client."""

    __tablename__ = "clients"

    # uuid.UUID maps to Postgres's native UUID type.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    documents: Mapped[list["SourceDocument"]] = relationship(back_populates="client")


class SourceDocument(Base):
    """Metadata for an uploaded file. The file itself lives in storage, not the DB."""

    __tablename__ = "source_documents"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # No ON DELETE CASCADE: a client with documents can't be deleted by accident,
    # which would leave their files orphaned in storage.
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # Hex SHA-256 of the file contents, for integrity checks and spotting duplicates.
    sha256: Mapped[str] = mapped_column(String(64))
    # Where the storage backend keeps the file (e.g. "<client_id>/<document_id>").
    storage_key: Mapped[str] = mapped_column(String(512), unique=True)
    # NULL for documents uploaded before kinds existed, or without one.
    kind: Mapped[DocumentKind | None] = mapped_column(
        Enum(
            DocumentKind,
            native_enum=False,
            length=20,
            values_callable=lambda e: [member.value for member in e],
        ),
        nullable=True,
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    client: Mapped[Client] = relationship(back_populates="documents")
    extracted_text: Mapped["ExtractedText | None"] = relationship(
        back_populates="document", cascade="all, delete-orphan", passive_deletes=True
    )


class ExtractedText(Base):
    """Derived plain text for a source document, stored separately from its file."""

    __tablename__ = "extracted_texts"

    # Using the document ID as the primary key enforces one result per document.
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("source_documents.id", ondelete="CASCADE"), primary_key=True
    )
    text: Mapped[str] = mapped_column(Text)
    extracted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    document: Mapped[SourceDocument] = relationship(back_populates="extracted_text")


class JobStatus(str, enum.Enum):
    """Where an onboarding-agent run is. #37 adds recovery and retries on top."""

    PENDING = "pending"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class OnboardingJob(Base):
    """One onboarding-agent run on a client's transcript and intake answers (#36).

    A job is started once both files are uploaded, never on a single upload, so
    the agent always drafts from a complete set. The two documents are pinned
    on the job: the agent reads exactly these, not whatever else the client has.
    One job per transcript/intake pair, so asking again returns the same job.

    The row is committed as pending before anything runs, so a crash can't lose
    it (#37). A runner claims it with a lease; if the lease runs out before the
    job finishes, the worker treats it as abandoned and retries it.
    """

    __tablename__ = "onboarding_jobs"
    __table_args__ = (UniqueConstraint("transcript_document_id", "intake_document_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"), index=True)
    transcript_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("source_documents.id"), index=True
    )
    intake_document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("source_documents.id"), index=True
    )
    # Older jobs have no recorded initiator.
    initiated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    status: Mapped[JobStatus] = mapped_column(
        Enum(
            JobStatus,
            native_enum=False,
            length=20,
            values_callable=lambda e: [member.value for member in e],
        ),
        default=JobStatus.PENDING,
        nullable=False,
        index=True,
    )
    # Short, user-safe reason when status is failed; details go to the server log.
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The draft profile version this run produced, when it succeeded.
    result_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("client_profile_versions.id"), nullable=True
    )
    # How many times a runner has claimed this job, including the current run.
    attempts: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # While running: when the claim expires and the job counts as abandoned.
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # While pending after a failed attempt: don't retry before this time.
    next_attempt_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # What the latest attempt's model calls used (#161), saved whether the
    # attempt succeeded or failed. Empty until the model has answered once.
    model_provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # 1, or 2 when the repair attempt ran.
    model_calls: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # Totals over those calls; null if the provider didn't report a count.
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    result_version: Mapped["ClientProfileVersion | None"] = relationship()

    @property
    def result_profile_id(self) -> uuid.UUID | None:
        """The profile the draft belongs to; a link to the draft needs both IDs."""
        version = self.result_version
        return version.client_profile_id if version else None


class OnboardingJobRun(Base):
    """One attempt of an onboarding job that called the model (#222).

    The job row only keeps its latest attempt (#161), so retries and "Try
    again" would vanish from a monthly total. One row per attempt keeps every
    token that was spent, and the monthly limits add these rows up.
    Rows are only added, never changed.
    """

    __tablename__ = "onboarding_job_runs"
    __table_args__ = (Index("ix_onboarding_job_runs_finished_at", "finished_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("onboarding_jobs.id"), index=True
    )
    attempt: Mapped[int] = mapped_column(Integer, nullable=False)
    # succeeded, failed, or retrying (a temporary failure that will run again).
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    model_provider: Mapped[str | None] = mapped_column(String(50), nullable=True)
    model_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model_calls: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    model_duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Estimated from the AI_PRICE_* settings when the run finished; null if
    # the token counts are unknown.
    cost_usd: Mapped[float | None] = mapped_column(
        Numeric(12, 6, asdecimal=False), nullable=True
    )


class ClientProfile(Base):
    """A profile associated with a client. Versioned — never mutate, always append."""

    __tablename__ = "client_profiles"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    versions: Mapped[list["ClientProfileVersion"]] = relationship(
        back_populates="profile"
    )


class ClientProfileVersion(Base):
    """An immutable snapshot of a ClientProfile at a point in time.

    Never overwrite snapshot data — insert a new row with an incremented version_number.
    Approval metadata may be set separately by the approval workflow.
    The data column is a placeholder until the profile schema is defined.
    """

    __tablename__ = "client_profile_versions"
    __table_args__ = (UniqueConstraint("client_profile_id", "version_number"),)
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    client_profile_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("client_profiles.id"), index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # Placeholder: replace with typed columns once the profile schema is agreed on.
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    status: Mapped[ReviewStatus] = _status_column()
    # TODO: make approved_by a foreign key to users once authentication exists.
    approved_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Set together by the Reject action (#63); a rejected draft never gets approved.
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # The signed-in user who rejected it (#62). Not a foreign key, like approved_by.
    rejected_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    profile: Mapped[ClientProfile] = relationship(back_populates="versions")


class Playbook(Base):
    """A shared context/knowledge store. Versioned — never mutate, always append."""

    __tablename__ = "playbooks"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    versions: Mapped[list["PlaybookVersion"]] = relationship(back_populates="playbook")


class PlaybookVersion(Base):
    """An immutable snapshot of a Playbook samething as clientprofileversion"""

    __tablename__ = "playbook_versions"
    __table_args__ = (UniqueConstraint("playbook_id", "version_number"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    playbook_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("playbooks.id"), index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    # Placeholder: replace with typed columns once the playbook schema is agreed on.
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    status: Mapped[ReviewStatus] = _status_column()
    approved_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    playbook: Mapped[Playbook] = relationship(back_populates="versions")


class Artifact(Base):
    """A logical deliverable for a client"""

    __tablename__ = "artifacts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    client_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("clients.id"), index=True)
    kind: Mapped[str] = mapped_column(String(50), index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    versions: Mapped[list["ArtifactVersion"]] = relationship(back_populates="artifact")


class ArtifactVersion(Base):
    """
    Output based on the current latest version inputs.
    The two input foreign keys are what make staleness detectable.
    Becomes stale once either or both inputs are stale.
    """

    __tablename__ = "artifact_versions"
    __table_args__ = (UniqueConstraint("artifact_id", "version_number"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    artifact_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("artifacts.id"), index=True
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    client_profile_version_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("client_profile_versions.id"), index=True
    )
    playbook_version_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("playbook_versions.id"), index=True, nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    status: Mapped[ReviewStatus] = _status_column()
    approved_by: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Why/when it went stale. approved_at is kept so history shows it WAS approved.
    stale_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    stale_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    artifact: Mapped[Artifact] = relationship(back_populates="versions")


# --- Sign-in: roles, users, one-time invitations and sessions ---------------------------
# Raw tokens (invite links, session cookies, CSRF tokens) are never stored. Only their
# SHA-256 hashes are, so a database leak does not hand out working tokens.


class Role(str, enum.Enum):
    """What a user is allowed to do. See the permissions table on the wiki."""

    ADMIN = "admin"
    REVIEWER = "reviewer"
    STAFF = "staff"
    VIEWER = "viewer"


def _role_column():
    # Stored as text ("admin"), not a Postgres enum type, so adding a role is not a migration.
    return Enum(
        Role,
        native_enum=False,
        length=20,
        values_callable=lambda e: [member.value for member in e],
    )


class User(Base):
    """A person who can sign in. Created from an invitation (or by the create_admin script)."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # Always stored lowercase, so "Maya@x.com" and "maya@x.com" are the same account.
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(255))
    # Argon2 hash. The password itself is never stored or logged.
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(_role_column())
    # Deactivating a user ends their access on their next request.
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ClientAccess(Base):
    """An explicit assignment giving one user access to one client."""

    __tablename__ = "client_access"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    client_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class Invitation(Base):
    """A one-time invite. Whoever holds the link can create the account, once, until it expires."""

    __tablename__ = "invitations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(String(320), index=True)
    initial_role: Mapped[Role] = mapped_column(_role_column())
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # Null when the invite was created by a script rather than by a signed-in admin.
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id"), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set when the invite is used. A non-null value means it can never be used again.
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class UserSession(Base):
    """A sign-in. The browser holds a random token in an HttpOnly cookie; we hold its hash.

    Named UserSession (not Session) so it cannot be confused with sqlalchemy.orm.Session.
    """

    __tablename__ = "sessions"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    # The CSRF token this session expects on every POST, PUT, PATCH and DELETE.
    csrf_token_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Set on logout. A revoked session never works again.
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class LoginAttempt(Base):
    """A failed login, kept briefly so repeated password guessing can be slowed down."""

    __tablename__ = "login_attempts"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    # The email that was typed (lowercased), whether or not an account exists for it.
    email: Mapped[str] = mapped_column(String(320), index=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


# --- Immutability guard START -----------------
_IMMUTABLE = {
    ClientProfileVersion: ("data", "version_number", "client_profile_id"),
    PlaybookVersion: ("data", "version_number", "playbook_id"),
    ArtifactVersion: (
        "data",
        "version_number",
        "artifact_id",
        "client_profile_version_id",
        "playbook_version_id",
    ),
}


def _make_guard(fields: tuple[str, ...]):
    def guard(mapper, connection, target):
        state = inspect(target)
        for name in fields:
            if state.attrs[name].history.has_changes():
                raise ValueError(
                    f"{type(target).__name__}.{name} is immutable; create a new version"
                )
        approved = state.attrs.approved_at.history
        if (
            approved.has_changes()
            and approved.deleted
            and approved.deleted[0] is not None
        ):
            raise ValueError("approved_at is already set and cannot be changed")
        for name in ("rejection_reason", "rejected_at", "rejected_by"):
            if name not in state.attrs:
                continue
            rejected = state.attrs[name].history
            if (
                rejected.has_changes()
                and rejected.deleted
                and rejected.deleted[0] is not None
            ):
                raise ValueError(f"{name} is already set and cannot be changed")

    return guard


for _model, _fields in _IMMUTABLE.items():
    event.listen(_model, "before_update", _make_guard(_fields))
# ------Immutability guard  END----------------


class AuditEvent(Base):
    """An append-only record of an attributed workflow action."""

    __tablename__ = "audit_events"
    # The audit log view reads newest first and pages on (created_at, id) (#71).
    __table_args__ = (Index("ix_audit_events_created_at_id", "created_at", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    actor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id"))
    target_user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(40))
    object_type: Mapped[str] = mapped_column(String(40))
    object_id: Mapped[uuid.UUID] = mapped_column(index=True)
    version_id: Mapped[uuid.UUID | None] = mapped_column()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


event.listen(
    AuditEvent.__table__,
    "after_create",
    DDL("""
        CREATE OR REPLACE FUNCTION prevent_audit_event_changes()
        RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Audit events are append-only';
        END;
        $$;
        CREATE TRIGGER audit_events_append_only
        BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION prevent_audit_event_changes();
        CREATE TRIGGER audit_events_no_truncate
        BEFORE TRUNCATE ON audit_events
        FOR EACH STATEMENT EXECUTE FUNCTION prevent_audit_event_changes();
    """).execute_if(dialect="postgresql"),
)
