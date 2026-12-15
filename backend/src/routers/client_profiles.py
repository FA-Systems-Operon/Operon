"""Endpoints for creating and versioning client profiles."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from src.ai.source_prompt import SourceLinkedProfile
from src.approvals import approve_version
from src.audit import AuditAction, record_audit_event
from src.auth import RecordUser, ReviewerUser, StaffUser
from src.client_scope import ensure_client_access, ensure_profile_access
from src.db import get_db
from src.models import ClientProfile, ClientProfileVersion
from src.profile_sources import save_source_profile
from src.routers.errors import commit_or_http_error
from src.schemas import ClientProfileVersionOut, ProfileApprovalOut
from src.versioning import get_latest_approved, next_version

router = APIRouter(prefix="/api/v1/client-profiles", tags=["client-profiles"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post(
    "", response_model=ClientProfileVersionOut, status_code=status.HTTP_201_CREATED
)
def create_client_profile(
    client_id: uuid.UUID, db: DbSession, actor: StaffUser
) -> ClientProfileVersion:
    """Create a new client profile and its first version."""
    ensure_client_access(db, actor, client_id)
    profile = ClientProfile(client_id=client_id)
    db.add(profile)
    db.flush()  # assigns profile.id without committing

    version = ClientProfileVersion(
        client_profile_id=profile.id,
        version_number=1,
        data={},
    )
    db.add(version)
    db.flush()
    record_audit_event(
        db,
        actor_id=actor.id,
        action=AuditAction.DRAFT_CREATED,
        object_type="client_profile",
        object_id=profile.id,
        version_id=version.id,
    )
    db.commit()
    db.refresh(version)
    return version


@router.put("/{profile_id}", response_model=ClientProfileVersionOut)
def update_client_profile(
    profile_id: uuid.UUID, data: dict, db: DbSession, actor: ReviewerUser
) -> ClientProfileVersion:
    """Create a new immutable version of a client profile instead of overwriting."""
    ensure_profile_access(db, actor, profile_id)
    profile = db.get(ClientProfile, profile_id, with_for_update=True)
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client profile not found")

    version_number = next_version(db, ClientProfileVersion, profile_id)
    version = ClientProfileVersion(
        client_profile_id=profile_id,
        version_number=version_number,
        data=data,
    )
    db.add(version)
    db.flush()
    record_audit_event(
        db,
        actor_id=actor.id,
        action=AuditAction.EDIT,
        object_type="client_profile",
        object_id=profile_id,
        version_id=version.id,
    )
    db.commit()
    db.refresh(version)
    return version


@router.post(
    "/{profile_id}/source-drafts",
    response_model=ClientProfileVersionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_source_draft(
    profile_id: uuid.UUID, body: SourceLinkedProfile, db: DbSession, actor: StaffUser
) -> ClientProfileVersion:
    """Save a generated draft only when its evidence matches stored client text."""
    ensure_profile_access(db, actor, profile_id)
    try:
        version = save_source_profile(db, profile_id, body)
        record_audit_event(
            db,
            actor_id=actor.id,
            action=AuditAction.DRAFT_CREATED,
            object_type="client_profile",
            object_id=profile_id,
            version_id=version.id,
        )
        db.commit()
    except LookupError as error:
        db.rollback()
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(error)) from error
    except ValueError as error:
        db.rollback()
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)
        ) from error
    except Exception:
        db.rollback()
        raise
    db.refresh(version)
    return version


@router.get("/{profile_id}/versions", response_model=list[ClientProfileVersionOut])
def list_client_profile_versions(
    profile_id: uuid.UUID, db: DbSession, user: ReviewerUser
) -> list[ClientProfileVersion]:
    """Return all versions of a client profile, oldest first."""
    ensure_profile_access(db, user, profile_id)
    profile = db.get(ClientProfile, profile_id)
    if profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client profile not found")

    return sorted(profile.versions, key=lambda v: v.version_number)


@router.get("/{profile_id}/latest-approved", response_model=ClientProfileVersionOut)
def latest_approved_client_profile(
    profile_id: uuid.UUID, db: DbSession, user: RecordUser
) -> ClientProfileVersion:
    """Return the highest approved version number, regardless of approval time."""
    ensure_profile_access(db, user, profile_id)
    if db.get(ClientProfile, profile_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client profile not found")
    version = get_latest_approved(db, ClientProfileVersion, profile_id)
    if version is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No approved version found")
    return version


@router.post(
    "/{profile_id}/versions/{version_id}/approve", response_model=ProfileApprovalOut
)
def approve_client_profile_version(
    profile_id: uuid.UUID,
    version_id: uuid.UUID,
    db: DbSession,
    reviewer: ReviewerUser,
) -> ProfileApprovalOut:
    """Approve the latest open version through the shared approval service.

    Same rules and result as the review screen's approve route: the version is
    saved as a new approved version, artifacts built from older versions are
    marked stale in the same transaction, and the signed-in reviewer or admin is
    recorded as the approver. Nothing in the request body is read.
    """
    ensure_profile_access(db, reviewer, profile_id)
    with commit_or_http_error(db):
        approval = approve_version(
            db, ClientProfileVersion, profile_id, version_id, reviewer
        )
    db.refresh(approval.version)
    return ProfileApprovalOut(
        version=ClientProfileVersionOut.model_validate(approval.version),
        newly_stale_artifact_version_ids=[a.id for a in approval.newly_stale],
    )
