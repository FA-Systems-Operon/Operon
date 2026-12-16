# AI contribution: 50% or more AI-generated

"""#245 One approval service: every approve route gives the same answers.

The four approve routes (old profile route, review screen, playbook, artifact)
all call src.approvals.approve_version, so each status rule is checked on each
route here, with the approver always taken from the session.
"""

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import OperationalError

from src.approvals import ALREADY_APPROVED, NOT_LATEST, STALE_INPUTS, approve_version
from src.auth import current_user
from src.db import SessionLocal
from src.main import app
from src.models import (
    Artifact,
    ArtifactVersion,
    AuditEvent,
    ClientProfile,
    ClientProfileVersion,
    Playbook,
    PlaybookVersion,
    ReviewStatus,
    Role,
)

DRAFT = {"name": "Maya Chen", "needs": ["More bookings"]}
ROUTES = ["profile", "review", "playbook", "artifact"]


@dataclass
class Target:
    """One open version that a route can approve, and how to reach it."""

    http: object
    approver_id: uuid.UUID
    url: str
    model: type
    version: object
    parent_id: uuid.UUID


@pytest.fixture
def reviewer(sign_in, assign_all_clients):
    http, user = sign_in(Role.REVIEWER)
    return http, assign_all_clients(user)


@pytest.fixture
def admin(sign_in):
    return sign_in(Role.ADMIN)


@pytest.fixture
def target(db_session, reviewer, admin, profile_factory, playbook_factory):
    """Build the open, latest version for a route; extra fields set its state."""

    def build(route, **state):
        if route in ("profile", "review"):
            version = profile_factory(data=dict(DRAFT))
            parent_id, model = version.client_profile_id, ClientProfileVersion
            prefix = (
                "/api/v1/client-profiles"
                if route == "profile"
                else "/api/v1/reviews/profiles"
            )
            http, user = reviewer
        elif route == "playbook":
            version = playbook_factory(data={"rule": "x"})
            parent_id, model = version.playbook_id, PlaybookVersion
            prefix = "/api/v1/playbooks"
            http, user = admin
        else:
            profile = profile_factory(approved=True, data=dict(DRAFT))
            artifact = Artifact(client_id=profile.profile.client_id, kind="brief")
            db_session.add(artifact)
            db_session.flush()
            version = ArtifactVersion(
                artifact_id=artifact.id,
                version_number=1,
                data={"headline": "hello"},
                client_profile_version_id=profile.id,
            )
            db_session.add(version)
            parent_id, model = artifact.id, ArtifactVersion
            prefix = "/api/v1/artifacts"
            http, user = reviewer
        for name, value in state.items():
            setattr(version, name, value)
        db_session.commit()
        url = f"{prefix}/{parent_id}/versions/{version.id}/approve"
        return Target(http, user.id, url, model, version, parent_id)

    return build


def add_newer_version(db_session, t: Target):
    """A newer version of the same parent, so t.version is no longer the latest."""
    column = {
        ClientProfileVersion: "client_profile_id",
        PlaybookVersion: "playbook_id",
        ArtifactVersion: "artifact_id",
    }[t.model]
    fields = {column: t.parent_id, "version_number": 2, "data": dict(DRAFT)}
    if t.model is ArtifactVersion:
        fields["client_profile_version_id"] = t.version.client_profile_version_id
    db_session.add(t.model(**fields))
    db_session.commit()


def approve_events(db_session):
    db_session.expire_all()
    return db_session.scalars(
        select(AuditEvent).where(AuditEvent.action == "approve")
    ).all()


# --- the approver comes from the session -----------------------------------------


@pytest.mark.parametrize("route", ROUTES)
def test_approving_records_the_signed_in_user_even_if_the_body_names_someone_else(
    db_session, target, route
):
    t = target(route)
    someone_else = str(uuid.uuid4())

    response = t.http.post(t.url, json={"approved_by": someone_else})

    assert response.status_code in (200, 201), response.text
    body = response.json()
    approved = body.get("version", body)
    assert approved["status"] == "approved"
    assert approved["approved_by"] == str(t.approver_id)
    assert approved["approved_at"] is not None
    [event] = approve_events(db_session)
    assert event.actor_id == t.approver_id
    assert event.object_id == t.parent_id
    assert str(event.version_id) == approved["id"]


# --- who may approve -------------------------------------------------------------


@pytest.mark.parametrize("route", ["playbook", "artifact"])
def test_a_request_with_no_session_cannot_approve(client, db_session, target, route):
    t = target(route)
    app.dependency_overrides.pop(current_user, None)  # the client has no session

    assert client.post(t.url).status_code == 401
    db_session.refresh(t.version)
    assert t.version.approved_at is None


@pytest.mark.parametrize("route", ["playbook", "artifact"])
def test_a_viewer_cannot_approve(db_session, sign_in, target, route):
    t = target(route)
    viewer, _ = sign_in(Role.VIEWER)

    assert viewer.post(t.url).status_code == 403
    db_session.refresh(t.version)
    assert t.version.approved_at is None
    assert approve_events(db_session) == []


def test_a_reviewer_cannot_approve_a_playbook(db_session, reviewer, target):
    t = target("playbook")

    assert reviewer[0].post(t.url).status_code == 403
    db_session.refresh(t.version)
    assert t.version.approved_at is None


# --- each status rule gives the same answer on every route ------------------------


def _approved_state():
    return {
        "status": ReviewStatus.APPROVED,
        "approved_by": uuid.uuid4(),
        "approved_at": datetime.now(UTC),
    }


@pytest.mark.parametrize("route", ROUTES)
def test_already_approved_is_the_same_409_on_every_route(db_session, target, route):
    t = target(route, **_approved_state())

    response = t.http.post(t.url)

    assert response.status_code == 409
    assert response.json() == {"detail": ALREADY_APPROVED}
    assert approve_events(db_session) == []


@pytest.mark.parametrize("route", ROUTES)
def test_not_the_latest_is_the_same_409_on_every_route(db_session, target, route):
    t = target(route)
    add_newer_version(db_session, t)

    response = t.http.post(t.url)

    assert response.status_code == 409
    assert response.json() == {"detail": NOT_LATEST}
    db_session.refresh(t.version)
    assert t.version.approved_at is None
    assert approve_events(db_session) == []


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("status", [ReviewStatus.REJECTED, ReviewStatus.STALE])
def test_a_closed_version_is_the_same_409_on_every_route(
    db_session, target, route, status
):
    t = target(route, status=status)

    response = t.http.post(t.url)

    assert response.status_code == 409
    assert response.json() == {"detail": f"Cannot approve a {status.value} version"}
    assert approve_events(db_session) == []


@pytest.mark.parametrize("route", ROUTES)
def test_a_repeated_approve_is_refused(db_session, target, route):
    t = target(route)

    assert t.http.post(t.url).status_code in (200, 201)
    second = t.http.post(t.url)

    assert second.status_code == 409
    assert second.json()["detail"] in (ALREADY_APPROVED, NOT_LATEST)
    assert len(approve_events(db_session)) == 1


def test_stale_inputs_mark_the_artifact_stale_and_409(db_session, target):
    t = target("artifact")
    # A newer approved profile version supersedes the artifact's input.
    pinned = db_session.get(ClientProfileVersion, t.version.client_profile_version_id)
    db_session.add(
        ClientProfileVersion(
            client_profile_id=pinned.client_profile_id,
            version_number=2,
            data=dict(DRAFT),
            **_approved_state(),
        )
    )
    db_session.commit()

    response = t.http.post(t.url)

    assert response.status_code == 409
    assert response.json() == {"detail": STALE_INPUTS}
    db_session.refresh(t.version)
    # The stale marking is kept even though the approval was refused.
    assert t.version.status == ReviewStatus.STALE
    assert t.version.approved_at is None
    assert approve_events(db_session) == []


# --- lock order (review on #316) -------------------------------------------------


def _wait_for_a_lock_wait(db, timeout=5.0):
    """Wait until some session in this database is blocked on a row lock."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        waiting = db.scalar(
            text(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE datname = current_database() AND wait_event_type = 'Lock'"
            )
        )
        if waiting:
            return
        time.sleep(0.05)
    raise AssertionError("the approval never waited for the input lock")


@pytest.mark.parametrize("held", [ClientProfile, Playbook])
def test_artifact_approval_locks_its_inputs_before_the_version_row(
    db_session, reviewer, profile_factory, playbook_factory, held
):
    """Profile and playbook approvals lock their parent, then the artifact
    versions they mark stale. Artifact approval must take the input locks before
    the version row, or the two can deadlock."""
    profile_version = profile_factory(approved=True, data=dict(DRAFT))
    playbook_version = playbook_factory(approved=True, data={"rule": "x"})
    artifact = Artifact(client_id=profile_version.profile.client_id, kind="brief")
    db_session.add(artifact)
    db_session.flush()
    version = ArtifactVersion(
        artifact_id=artifact.id,
        version_number=1,
        data={"headline": "hello"},
        client_profile_version_id=profile_version.id,
        playbook_version_id=playbook_version.id,
    )
    db_session.add(version)
    db_session.commit()
    held_id = (
        profile_version.client_profile_id
        if held is ClientProfile
        else playbook_version.playbook_id
    )
    artifact_id, version_id = artifact.id, version.id
    approver = SimpleNamespace(id=reviewer[1].id)

    def approve():
        with SessionLocal() as db:
            db.execute(text("SET LOCAL lock_timeout = '10s'"))
            approve_version(db, ArtifactVersion, artifact_id, version_id, approver)
            db.commit()

    # A profile or playbook approval in progress: it holds its parent lock.
    with SessionLocal() as other_approval, SessionLocal() as probe:
        other_approval.get(held, held_id, with_for_update=True)
        with ThreadPoolExecutor(max_workers=1) as pool:
            approving = pool.submit(approve)
            _wait_for_a_lock_wait(probe)
            try:
                # Its next step is locking the artifact versions it marks stale.
                # That row must still be free while the artifact approval waits.
                probe.execute(text("SET LOCAL lock_timeout = '1s'"))
                probe.scalar(
                    select(ArtifactVersion.id)
                    .where(ArtifactVersion.id == version_id)
                    .with_for_update(nowait=True)
                )
            except OperationalError:
                pytest.fail("artifact approval locked the version row first")
            finally:
                probe.rollback()
                other_approval.rollback()
            approving.result(timeout=10)

    db_session.expire_all()
    approved = db_session.get(ArtifactVersion, version_id)
    assert approved.status == ReviewStatus.APPROVED
    assert approved.approved_by == reviewer[1].id
