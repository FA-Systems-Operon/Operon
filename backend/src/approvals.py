# AI contribution: 50% or more AI-generated

"""One approval service for client profile, playbook and artifact versions (#245).

Every approve route calls approve_version(), so the status rules, the approver,
staleness marking and the audit event are decided in one place. The caller owns
commit/rollback, like the other services.
"""

import uuid
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.audit import AuditAction, record_audit_event
from src.models import (
    Artifact,
    ArtifactVersion,
    ClientProfile,
    ClientProfileVersion,
    Playbook,
    PlaybookVersion,
    ReviewStatus,
    User,
)
from src.staleness import (
    _mark,
    is_artifact_stale,
    mark_stale_for_client_profile,
    mark_stale_for_playbook,
)
from src.versioning import next_version

type Version = ClientProfileVersion | PlaybookVersion | ArtifactVersion

ALREADY_APPROVED = "Version is already approved"
NOT_LATEST = "A newer version exists. Reload it."
STALE_INPUTS = (
    "Inputs are out of date; this version is now stale. "
    "Create a new version from the current approved context."
)
NO_DRAFT_DATA = "This version has no draft data to approve"


class ApprovalConflict(Exception):
    """The version cannot be approved in its current state (HTTP 409)."""


class StaleInputsError(ApprovalConflict):
    """The artifact's inputs were superseded. The version has been marked stale,
    and the caller should commit that marking before reporting the conflict."""


@dataclass(frozen=True)
class _Kind:
    parent: type[ClientProfile | Playbook | Artifact]
    parent_column: str
    object_type: str
    parent_missing: str
    version_missing: str


_KINDS: dict[type, _Kind] = {
    ClientProfileVersion: _Kind(
        ClientProfile,
        "client_profile_id",
        "client_profile",
        "Client profile not found",
        "Profile version not found",
    ),
    PlaybookVersion: _Kind(
        Playbook,
        "playbook_id",
        "playbook",
        "Playbook not found",
        "Playbook version not found",
    ),
    ArtifactVersion: _Kind(
        Artifact,
        "artifact_id",
        "artifact",
        "Artifact version not found",
        "Artifact version not found",
    ),
}


@dataclass(frozen=True)
class Approval:
    """The approved version and the artifact versions the approval made stale."""

    version: Version
    newly_stale: list[ArtifactVersion]


def check_approvable(
    db: Session, model: type[Version], parent_id: uuid.UUID, version: Version
) -> None:
    """The status rules every approve route shares. Raises ApprovalConflict."""
    if version.approved_at is not None or version.status == ReviewStatus.APPROVED:
        raise ApprovalConflict(ALREADY_APPROVED)
    if version.status not in (ReviewStatus.DRAFT, ReviewStatus.IN_REVIEW):
        raise ApprovalConflict(f"Cannot approve a {version.status.value} version")
    column = getattr(model, _KINDS[model].parent_column)
    latest_id = db.scalar(
        select(model.id)
        .where(column == parent_id)
        .order_by(model.version_number.desc())
        .limit(1)
    )
    if latest_id != version.id:
        raise ApprovalConflict(NOT_LATEST)


def _lock_artifact_inputs(db: Session, version: ArtifactVersion) -> None:
    """Lock the input parents (profile, then playbook), as the artifact create
    routes do. This must happen before the artifact version row is locked:
    profile and playbook approvals lock their parent and then the artifact
    versions they mark stale, so the other order could deadlock."""
    pv = db.get(ClientProfileVersion, version.client_profile_version_id)
    db.get(ClientProfile, pv.client_profile_id, with_for_update=True)
    if version.playbook_version_id is not None:
        pbv = db.get(PlaybookVersion, version.playbook_version_id)
        db.get(Playbook, pbv.playbook_id, with_for_update=True)


def _check_artifact_inputs(db: Session, version: ArtifactVersion) -> None:
    """With the inputs locked, mark the version stale if they were superseded."""
    if is_artifact_stale(
        db, version.client_profile_version_id, version.playbook_version_id
    ):
        _mark([version], "Inputs were superseded before this version was approved.")
        db.flush()
        raise StaleInputsError(STALE_INPUTS)


def _stamp(db: Session, version: Version, approver: User) -> Version:
    """Record the approval. A profile draft is saved as a new approved version so
    the draft row stays as it was; playbook and artifact versions are approved in
    place, because artifacts pin those exact rows."""
    now = datetime.now(UTC)
    if isinstance(version, ClientProfileVersion):
        if not isinstance(version.data, dict) or not version.data:
            raise ValueError(NO_DRAFT_DATA)
        approved = ClientProfileVersion(
            client_profile_id=version.client_profile_id,
            version_number=next_version(
                db, ClientProfileVersion, version.client_profile_id
            ),
            status=ReviewStatus.APPROVED,
            data=deepcopy(version.data),
            approved_by=approver.id,
            approved_at=now,
        )
        db.add(approved)
    else:
        approved = version
        approved.status = ReviewStatus.APPROVED
        approved.approved_by = approver.id
        approved.approved_at = now
    db.flush()
    return approved


def approve_version(
    db: Session,
    model: type[Version],
    parent_id: uuid.UUID,
    version_id: uuid.UUID,
    approver: User,
) -> Approval:
    """Approve one version as the signed-in approver. Caller owns commit/rollback.

    Raises LookupError (not found), ApprovalConflict (status rules, including
    StaleInputsError for an artifact) or ValueError (a profile draft with no data).
    Approval, staleness marking and the audit event share one transaction.
    """
    kind = _KINDS[model]
    # Lock order, the same everywhere: artifact, client profile, playbook, then
    # version rows. Locking the parent first serialises approvals with new
    # versions and with artifact creation, which take the same lock.
    if db.get(kind.parent, parent_id, with_for_update=True) is None:
        raise LookupError(kind.parent_missing)
    query = select(model).where(
        model.id == version_id,
        getattr(model, kind.parent_column) == parent_id,
    )
    if model is ArtifactVersion:
        # Read the pinned inputs without a row lock (they never change), and
        # lock their parents before the version row.
        pinned = db.scalar(query)
        if pinned is None:
            raise LookupError(kind.version_missing)
        _lock_artifact_inputs(db, pinned)
    version = db.scalar(
        query.with_for_update().execution_options(populate_existing=True)
    )
    if version is None:
        raise LookupError(kind.version_missing)

    check_approvable(db, model, parent_id, version)
    if isinstance(version, ArtifactVersion):
        _check_artifact_inputs(db, version)

    approved = _stamp(db, version, approver)
    if isinstance(approved, ClientProfileVersion):
        newly_stale = mark_stale_for_client_profile(db, parent_id)
    elif isinstance(approved, PlaybookVersion):
        newly_stale = mark_stale_for_playbook(db, parent_id)
    else:
        newly_stale = []

    record_audit_event(
        db,
        actor_id=approver.id,
        action=AuditAction.APPROVE,
        object_type=kind.object_type,
        object_id=parent_id,
        version_id=approved.id,
    )
    return Approval(version=approved, newly_stale=newly_stale)
