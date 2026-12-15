"""Transactional version numbering for immutable version records.

Uses SELECT FOR UPDATE to lock existing version rows before reading the max,
so concurrent requests cannot both read the same max and produce duplicate
version numbers.
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.models import ArtifactVersion, ClientProfileVersion, PlaybookVersion

_PARENT_COLUMNS = {
    ClientProfileVersion: ClientProfileVersion.client_profile_id,
    PlaybookVersion: PlaybookVersion.playbook_id,
    ArtifactVersion: ArtifactVersion.artifact_id,
}


def next_version(
    db: Session,
    model: type[ClientProfileVersion | PlaybookVersion | ArtifactVersion],
    parent_id: uuid.UUID,
) -> int:
    """Lock existing versions and return the next number for this parent.

    Artifact callers should also hold the Artifact row lock.
    """
    rows = db.scalars(
        select(model.version_number)
        .where(_PARENT_COLUMNS[model] == parent_id)
        .with_for_update()
    )
    return max(rows, default=0) + 1


def get_latest_approved[T: (ClientProfileVersion, PlaybookVersion)](
    db: Session, model: type[T], parent_id: uuid.UUID
) -> T | None:
    """Return the highest numbered approved snapshot, or None if none exists.

    Approval time is metadata, not ordering: approving an older version later
    must not roll back the current approved record. ID breaks legacy duplicate
    version-number ties deterministically.
    """
    return db.scalar(
        select(model)
        .where(_PARENT_COLUMNS[model] == parent_id, model.approved_at.is_not(None))
        .order_by(model.version_number.desc(), model.id.desc())
        .limit(1)
    )
