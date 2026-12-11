# AI contribution: 50% or more
"""Endpoints for creating, listing and looking up clients."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from src.audit import AuditAction, record_audit_event
from src.auth import RecordUser, ReviewerUser, StaffUser
from src.client_scope import client_filter, ensure_client_access
from src.db import get_db
from src.models import (
    Client,
    ClientAccess,
    ClientProfile,
    ClientProfileVersion,
    Role,
)
from src.schemas import ClientIn, ClientOut, ClientProfileVersionOut

router = APIRouter(prefix="/api/v1/clients", tags=["clients"])

DbSession = Annotated[Session, Depends(get_db)]


@router.post("", response_model=ClientOut, status_code=status.HTTP_201_CREATED)
def create_client(body: ClientIn, db: DbSession, staff: StaffUser) -> Client:
    """Create a new client. A non-admin creator is assigned to it, or they couldn't open it."""
    client = Client(name=body.name)
    db.add(client)
    if staff.role != Role.ADMIN:
        db.flush()  # assigns client.id
        db.add(ClientAccess(user_id=staff.id, client_id=client.id))
        record_audit_event(
            db,
            actor_id=staff.id,
            action=AuditAction.CLIENT_ACCESS_GRANTED,
            object_type="client",
            object_id=client.id,
            target_user_id=staff.id,
        )
    db.commit()
    db.refresh(client)  # loads id and created_at filled in by Postgres
    return client


@router.get("", response_model=list[ClientOut])
def list_clients(db: DbSession, user: RecordUser) -> list[Client]:
    """Return the user's clients, sorted by name, for pickers such as the upload screen."""
    # lower() keeps the order case-insensitive under any database collation.
    query = (
        select(Client)
        .where(client_filter(user, Client.id))
        .order_by(func.lower(Client.name), Client.id)
    )
    return list(db.scalars(query))


@router.get("/{client_id}", response_model=ClientOut)
def get_client(client_id: uuid.UUID, db: DbSession, user: RecordUser) -> Client:
    """Return a client by ID."""
    ensure_client_access(db, user, client_id)
    client = db.get(Client, client_id)
    if client is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Client not found")
    return client


@router.get(
    "/{client_id}/profile-versions",
    response_model=list[ClientProfileVersionOut],
)
def list_client_profile_versions(
    client_id: uuid.UUID,
    db: DbSession,
    user: ReviewerUser,
) -> list[ClientProfileVersion]:
    """Return all profile versions belonging to an accessible client."""
    ensure_client_access(db, user, client_id)

    if db.get(Client, client_id) is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "Client not found",
        )

    query = (
        select(ClientProfileVersion)
        .join(
            ClientProfile,
            ClientProfileVersion.client_profile_id == ClientProfile.id,
        )
        .where(ClientProfile.client_id == client_id)
        .order_by(
            ClientProfile.created_at,
            ClientProfile.id,
            ClientProfileVersion.version_number,
        )
    )

    return list(db.scalars(query))
