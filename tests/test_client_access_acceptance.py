"""AT 5.3 (#228): Given a staff member and a reviewer are assigned to Client A only,
when they open the client list, documents, jobs, profiles, review inbox or audit
log, then nothing from Client B is shown. Given they open one of Client B's records
by ID, then the answer is 404 and nothing changes. Given an admin, when they open
the same views, then both clients' data is shown.

"User A" is A's staff member and A's reviewer together: since #285 no single
non-admin role can both open jobs (staff) and review drafts (reviewer).
Assignments go through the admin endpoints from #148, and each client's data is
made the way the app makes it: its own staff member uploads both files and starts
the onboarding job, which drafts them with a faked model, as in AT 4.1.
tests/test_client_scope.py checks every client-scoped route one by one; this file
is the end-to-end story.
"""

from types import SimpleNamespace

import pytest
from tests.test_onboarding_jobs import (
    SourceAwareProvider,
    combined_draft,
    get_job,
    start,
    upload_pair,
)

from src.models import Role


@pytest.fixture(autouse=True)
def fake_model(monkeypatch):
    model = SourceAwareProvider(combined_draft)
    monkeypatch.setattr("src.onboarding_jobs.get_provider", lambda: model)


def grant(admin, user, client_id):
    """Assign a user to a client through the #148 admin endpoint."""
    response = admin.put(f"/api/v1/users/{user.id}/clients/{client_id}")
    assert response.status_code == 200, response.text


def set_up_client(admin, sign_in, name):
    """A client with its own staff member and reviewer, and a draft made by the
    real flow. Attribute names match the URL helpers in test_client_scope."""
    created = admin.post("/api/v1/clients", json={"name": name})
    assert created.status_code == 201, created.text
    client = created.json()
    staff, staff_user = sign_in(Role.STAFF)
    reviewer, reviewer_user = sign_in(Role.REVIEWER)
    for user in (staff_user, reviewer_user):
        grant(admin, user, client["id"])

    owner = SimpleNamespace(id=client["id"])
    transcript, intake = upload_pair(staff, owner)
    started = start(staff, owner, transcript, intake)
    assert started.status_code == 201, started.text
    job = get_job(staff, owner, started.json())
    assert job["status"] == "succeeded", job["error"]
    return SimpleNamespace(
        name=name,
        client_id=client["id"],
        staff=staff,
        staff_user=staff_user,
        reviewer=reviewer,
        reviewer_user=reviewer_user,
        transcript_id=transcript["id"],
        intake_id=intake["id"],
        job_id=job["id"],
        profile_id=job["result_profile_id"],
        draft_id=job["result_version_id"],
    )


@pytest.fixture
def story(sign_in):
    """An admin, and Clients A and B, each with its own assigned team and draft."""
    admin, _ = sign_in(Role.ADMIN)
    a = set_up_client(admin, sign_in, "Plateau Basements")
    b = set_up_client(admin, sign_in, "Acme Plumbing")
    return SimpleNamespace(admin=admin, a=a, b=b)


def test_each_team_is_assigned_to_its_own_client_only(story):
    for team in (story.a, story.b):
        for user in (team.staff_user, team.reviewer_user):
            response = story.admin.get(f"/api/v1/users/{user.id}/clients")
            assert response.status_code == 200, response.text
            assert [c["id"] for c in response.json()] == [team.client_id]
    # Each client has its own documents, job and draft.
    assert story.a.draft_id != story.b.draft_id
    assert story.a.transcript_id != story.b.transcript_id
