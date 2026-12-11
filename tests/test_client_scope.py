"""Client-scoped reads and writes are limited to assigned clients (#149).

Each route is called by the narrowest non-admin role its gate allows, for a client
that has every kind of record. Without an assignment the answer is the same 404 as
for records that don't exist, and nothing changes. With one, or as an admin (#208),
the route works as before.
"""

import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

from src.models import (
    Artifact,
    ArtifactVersion,
    AuditEvent,
    ClientAccess,
    ClientProfileVersion,
    DocumentKind,
    ExtractedText,
    OnboardingJob,
    ReviewStatus,
    Role,
    SourceDocument,
)


def build_world(db_session, stored_document, profile_factory, owner):
    """One client with documents, text, a profile draft, an artifact and a job."""
    transcript = stored_document(b"Maya Chen: I need more bookings.", owner=owner)
    intake = stored_document(b"Contact name: Maya Chen", "intake.txt", owner=owner)
    transcript.kind = DocumentKind.TRANSCRIPT
    intake.kind = DocumentKind.INTAKE
    db_session.add(
        ExtractedText(
            document_id=transcript.id, text="Maya Chen: I need more bookings."
        )
    )
    approved = profile_factory(owner, approved=True)
    draft = ClientProfileVersion(
        client_profile_id=approved.client_profile_id,
        version_number=2,
        data={"name": "Maya Chen"},
    )
    artifact = Artifact(client_id=owner.id, kind="campaign_brief")
    db_session.add_all([draft, artifact])
    db_session.flush()
    artifact_version = ArtifactVersion(
        artifact_id=artifact.id,
        version_number=1,
        data={"headline": "hello"},
        client_profile_version_id=approved.id,
    )
    job = OnboardingJob(
        client_id=owner.id,
        transcript_document_id=transcript.id,
        intake_document_id=intake.id,
    )
    db_session.add_all([artifact_version, job])
    db_session.commit()
    return SimpleNamespace(
        client_id=owner.id,
        transcript_id=transcript.id,
        intake_id=intake.id,
        profile_id=approved.client_profile_id,
        approved_id=approved.id,
        draft_id=draft.id,
        artifact_id=artifact.id,
        artifact_version_id=artifact_version.id,
        job_id=job.id,
    )


def missing_world():
    """IDs that match no record, to compare against an unassigned client's."""
    return SimpleNamespace(
        **{
            name: uuid.uuid4()
            for name in (
                "client_id",
                "transcript_id",
                "intake_id",
                "profile_id",
                "approved_id",
                "draft_id",
                "artifact_id",
                "artifact_version_id",
                "job_id",
            )
        }
    )


@pytest.fixture
def world(db_session, stored_document, profile_factory, client_factory):
    def build(name="Assigned Client"):
        return build_world(
            db_session, stored_document, profile_factory, client_factory(name)
        )

    return build


@pytest.fixture
def grant(db_session):
    def assign(user, client_id):
        db_session.add(ClientAccess(user_id=user.id, client_id=client_id))
        db_session.commit()

    return assign


def docs(w):
    return f"/api/v1/clients/{w.client_id}/documents"


def profile(w):
    return f"/api/v1/client-profiles/{w.profile_id}"


def review(w):
    return f"/api/v1/reviews/profiles/{w.profile_id}/versions/{w.draft_id}"


# (id, role allowed by the route's gate, request builder)
ROUTES = [
    (
        "get client",
        Role.REVIEWER,
        lambda w: ("GET", f"/api/v1/clients/{w.client_id}", {}),
    ),
    ("list documents", Role.REVIEWER, lambda w: ("GET", docs(w), {})),
    (
        "upload document",
        Role.STAFF,
        lambda w: (
            "POST",
            docs(w),
            {"files": {"file": ("notes.txt", b"Some notes.", "text/plain")}},
        ),
    ),
    (
        "extract document",
        Role.STAFF,
        lambda w: ("POST", f"{docs(w)}/{w.transcript_id}/extract", {}),
    ),
    (
        "get document text",
        Role.REVIEWER,
        lambda w: ("GET", f"{docs(w)}/{w.transcript_id}/text", {}),
    ),
    (
        "get document",
        Role.REVIEWER,
        lambda w: ("GET", f"{docs(w)}/{w.transcript_id}", {}),
    ),
    (
        "start onboarding job",
        Role.STAFF,
        lambda w: (
            "POST",
            f"/api/v1/clients/{w.client_id}/onboarding-jobs",
            {
                "json": {
                    "transcript_document_id": str(w.transcript_id),
                    "intake_document_id": str(w.intake_id),
                }
            },
        ),
    ),
    (
        "get onboarding job",
        Role.STAFF,
        lambda w: (
            "GET",
            f"/api/v1/clients/{w.client_id}/onboarding-jobs/{w.job_id}",
            {},
        ),
    ),
    (
        "create profile",
        Role.STAFF,
        lambda w: (
            "POST",
            "/api/v1/client-profiles",
            {"params": {"client_id": str(w.client_id)}},
        ),
    ),
    (
        "update profile",
        Role.REVIEWER,
        lambda w: ("PUT", profile(w), {"json": {"k": "v"}}),
    ),
    (
        "save source draft",
        Role.STAFF,
        lambda w: (
            "POST",
            f"{profile(w)}/source-drafts",
            {
                "json": {
                    "name": None,
                    "needs": [],
                    "goals": [],
                    "source_references": [],
                }
            },
        ),
    ),
    (
        "list profile versions",
        Role.REVIEWER,
        lambda w: ("GET", f"{profile(w)}/versions", {}),
    ),
    (
        "latest approved profile",
        Role.STAFF,
        lambda w: ("GET", f"{profile(w)}/latest-approved", {}),
    ),
    (
        "approve profile version",
        Role.REVIEWER,
        lambda w: ("POST", f"{profile(w)}/versions/{w.draft_id}/approve", {}),
    ),
    ("get review draft", Role.REVIEWER, lambda w: ("GET", review(w), {})),
    (
        "save review edits",
        Role.REVIEWER,
        lambda w: ("POST", f"{review(w)}/edits", {"json": {"changes": {}}}),
    ),
    (
        "reject review draft",
        Role.REVIEWER,
        lambda w: (
            "POST",
            f"{review(w)}/reject",
            {"json": {"reason": "Wrong client."}},
        ),
    ),
    (
        "approve review draft",
        Role.REVIEWER,
        lambda w: ("POST", f"{review(w)}/approve", {}),
    ),
    (
        "create artifact",
        Role.REVIEWER,
        lambda w: (
            "POST",
            "/api/v1/artifacts",
            {
                "json": {
                    "client_id": str(w.client_id),
                    "kind": "campaign_brief",
                    "client_profile_version_id": str(w.approved_id),
                }
            },
        ),
    ),
    (
        "create artifact version",
        Role.REVIEWER,
        lambda w: (
            "POST",
            f"/api/v1/artifacts/{w.artifact_id}/versions",
            {"json": {"client_profile_version_id": str(w.approved_id)}},
        ),
    ),
    (
        "list artifact versions",
        Role.REVIEWER,
        lambda w: ("GET", f"/api/v1/artifacts/{w.artifact_id}/versions", {}),
    ),
    (
        "approve artifact version",
        Role.REVIEWER,
        lambda w: (
            "POST",
            f"/api/v1/artifacts/{w.artifact_id}/versions/{w.artifact_version_id}/approve",
            {"json": {"approved_by": str(uuid.uuid4())}},
        ),
    ),
]

ROUTE_PARAMS = [pytest.param(role, build, id=name) for name, role, build in ROUTES]

COUNTED = (
    AuditEvent,
    SourceDocument,
    ExtractedText,
    ClientProfileVersion,
    Artifact,
    ArtifactVersion,
    OnboardingJob,
)


def counts(db_session):
    return {
        model.__name__: db_session.scalar(select(func.count()).select_from(model))
        for model in COUNTED
    }


def call(http, request):
    method, url, kwargs = request
    return http.request(method, url, **kwargs)


@pytest.mark.parametrize(("role", "build"), ROUTE_PARAMS)
def test_unassigned_client_is_not_found_and_unchanged(
    sign_in, db_session, world, role, build
):
    http, _ = sign_in(role)
    w = world()
    before = counts(db_session)

    response = call(http, build(w))

    assert response.status_code == 404, response.text
    db_session.expire_all()
    assert counts(db_session) == before


@pytest.mark.parametrize(("role", "build"), ROUTE_PARAMS)
def test_unassigned_client_looks_like_a_missing_one(sign_in, world, role, build):
    """The 404 for someone else's client must not reveal that the client exists."""
    http, _ = sign_in(role)

    unassigned = call(http, build(world()))
    missing = call(http, build(missing_world()))

    assert (unassigned.status_code, unassigned.json()) == (
        missing.status_code,
        missing.json(),
    )


@pytest.mark.parametrize(("role", "build"), ROUTE_PARAMS)
def test_assigned_client_is_reachable(sign_in, world, grant, role, build):
    http, user = sign_in(role)
    w = world()
    grant(user, w.client_id)

    response = call(http, build(w))

    assert response.status_code != 404, response.text
    assert response.status_code < 500, response.text


@pytest.mark.parametrize(("role", "build"), ROUTE_PARAMS)
def test_admin_reaches_every_client_without_assignment(sign_in, world, role, build):
    http, _ = sign_in(Role.ADMIN)

    response = call(http, build(world()))

    assert response.status_code != 404, response.text
    assert response.status_code < 500, response.text


def test_assignment_to_another_client_does_not_help(sign_in, world, grant):
    http, user = sign_in(Role.REVIEWER)
    mine, theirs = world("Mine"), world("Theirs")
    grant(user, mine.client_id)

    assert http.get(f"/api/v1/clients/{mine.client_id}").status_code == 200
    assert http.get(f"/api/v1/clients/{theirs.client_id}").status_code == 404
    assert http.get(f"{docs(theirs)}/{theirs.transcript_id}").status_code == 404


def test_cross_client_ids_do_not_bypass_the_check(sign_in, world, grant):
    """An assigned client in the path can't be used to reach another client's rows."""
    http, user = sign_in(Role.REVIEWER)
    mine, theirs = world("Mine"), world("Theirs")
    grant(user, mine.client_id)

    response = http.get(f"{docs(mine)}/{theirs.transcript_id}")
    assert response.status_code == 404

    response = http.post(
        "/api/v1/artifacts",
        json={
            "client_id": str(mine.client_id),
            "kind": "campaign_brief",
            "client_profile_version_id": str(theirs.approved_id),
        },
    )
    assert response.status_code == 404


def test_revoked_access_applies_on_the_next_request(sign_in, world, grant):
    http, user = sign_in(Role.REVIEWER)
    admin_http, _ = sign_in(Role.ADMIN)
    w = world()
    grant(user, w.client_id)
    assert http.get(f"/api/v1/clients/{w.client_id}").status_code == 200

    revoked = admin_http.delete(f"/api/v1/users/{user.id}/clients/{w.client_id}")

    assert revoked.status_code == 204
    assert http.get(f"/api/v1/clients/{w.client_id}").status_code == 404


def test_client_list_shows_only_assigned_clients(sign_in, world, grant):
    http, user = sign_in(Role.STAFF)
    admin_http, _ = sign_in(Role.ADMIN)
    mine, theirs = world("Mine"), world("Theirs")
    grant(user, mine.client_id)

    listed = [c["id"] for c in http.get("/api/v1/clients").json()]
    everyone = {c["id"] for c in admin_http.get("/api/v1/clients").json()}

    assert listed == [str(mine.client_id)]
    # The admin also sees the demo client the document fixtures create.
    assert {str(mine.client_id), str(theirs.client_id)} <= everyone


def test_user_without_assignments_sees_an_empty_client_list(sign_in, world):
    http, _ = sign_in(Role.REVIEWER)
    world()

    response = http.get("/api/v1/clients")

    assert response.status_code == 200
    assert response.json() == []


def test_review_inbox_shows_only_assigned_clients(sign_in, world, grant):
    http, user = sign_in(Role.REVIEWER)
    admin_http, _ = sign_in(Role.ADMIN)
    mine, theirs = world("Mine"), world("Theirs")
    grant(user, mine.client_id)

    inbox = http.get("/api/v1/reviews").json()
    everything = admin_http.get("/api/v1/reviews").json()

    assert [item["version_id"] for item in inbox] == [str(mine.draft_id)]
    assert {item["version_id"] for item in everything} == {
        str(mine.draft_id),
        str(theirs.draft_id),
    }


def test_stale_artifacts_show_only_assigned_clients(sign_in, db_session, world, grant):
    http, user = sign_in(Role.REVIEWER)
    admin_http, _ = sign_in(Role.ADMIN)
    mine, theirs = world("Mine"), world("Theirs")
    grant(user, mine.client_id)
    for w in (mine, theirs):
        version = db_session.get(ArtifactVersion, w.artifact_version_id)
        version.status = ReviewStatus.STALE
        version.stale_at = datetime.now(UTC)
    db_session.commit()

    stale = http.get("/api/v1/artifacts/stale").json()
    filtered = http.get(
        "/api/v1/artifacts/stale", params={"client_id": str(theirs.client_id)}
    ).json()
    everything = admin_http.get("/api/v1/artifacts/stale").json()

    assert [v["id"] for v in stale] == [str(mine.artifact_version_id)]
    assert filtered == []
    assert {v["id"] for v in everything} == {
        str(mine.artifact_version_id),
        str(theirs.artifact_version_id),
    }


def test_staff_creating_a_client_is_assigned_to_it(sign_in, db_session):
    http, user = sign_in(Role.STAFF)

    response = http.post("/api/v1/clients", json={"name": "New Client"})

    assert response.status_code == 201
    client_id = response.json()["id"]
    assert http.get(f"/api/v1/clients/{client_id}").status_code == 200
    event = db_session.scalar(select(AuditEvent))
    assert (event.action, event.actor_id, event.target_user_id) == (
        "client_access_granted",
        user.id,
        user.id,
    )
    assert str(event.object_id) == client_id


def test_admin_creating_a_client_gets_no_assignment(sign_in, db_session):
    http, _ = sign_in(Role.ADMIN)

    response = http.post("/api/v1/clients", json={"name": "New Client"})

    assert response.status_code == 201
    assert db_session.scalar(select(func.count()).select_from(ClientAccess)) == 0
    assert db_session.scalar(select(func.count()).select_from(AuditEvent)) == 0
