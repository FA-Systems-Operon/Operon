"""The one shared check that limits client-scoped data to assigned users (#149).

Admins can reach every client (#208). Every other role reaches only the clients it
has a ClientAccess row for (#148). A client the user is not assigned to gets the
same 404 as one that doesn't exist, so its existence isn't revealed.

Routes call these after their role check, so a wrong role still gets 403 first.
"""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import ColumnElement, select, true
from sqlalchemy.orm import Session

from src.models import Artifact, ClientAccess, ClientProfile, Role, User


def can_access_client(db: Session, user: User, client_id: uuid.UUID) -> bool:
    """True when the user may read and write this client's data."""
    if user.role == Role.ADMIN:
        return True
    return db.get(ClientAccess, (user.id, client_id)) is not None


def client_filter(user: User, client_id: ColumnElement) -> ColumnElement[bool]:
    """A WHERE clause keeping only rows whose client_id the user may access."""
    if user.role == Role.ADMIN:
        return true()
    return client_id.in_(
        select(ClientAccess.client_id).where(ClientAccess.user_id == user.id)
    )


def ensure_client_access(
    db: Session, user: User, client_id: uuid.UUID, detail: str = "Client not found"
) -> None:
    """Raise 404 unless the user may access this client."""
    if not can_access_client(db, user, client_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail)


def _ensure_parent_access(
    db: Session, user: User, client_id: uuid.UUID | None, detail: str
) -> None:
    # A missing record gives non-admins the same 404 as an unassigned client.
    # Admins fall through, so the route reports a missing record as before.
    if user.role == Role.ADMIN:
        return
    if client_id is None or not can_access_client(db, user, client_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail)


def ensure_profile_access(
    db: Session,
    user: User,
    profile_id: uuid.UUID,
    detail: str = "Client profile not found",
) -> None:
    """Raise 404 unless the user may access the client that owns this profile."""
    if user.role == Role.ADMIN:
        return
    client_id = db.scalar(
        select(ClientProfile.client_id).where(ClientProfile.id == profile_id)
    )
    _ensure_parent_access(db, user, client_id, detail)


def ensure_artifact_access(
    db: Session, user: User, artifact_id: uuid.UUID, detail: str = "Artifact not found"
) -> None:
    """Raise 404 unless the user may access the client that owns this artifact."""
    if user.role == Role.ADMIN:
        return
    client_id = db.scalar(select(Artifact.client_id).where(Artifact.id == artifact_id))
    _ensure_parent_access(db, user, client_id, detail)
