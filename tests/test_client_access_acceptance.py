# AI contribution: 50% or more AI-generated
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
from tests.test_client_scope import counts, docs, profile, review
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


AUDIT = "/api/v1/audit-events"


def identifiers(team):
    """Everything that would show a record of this client: its name and every ID."""
    return {
        team.name,
        team.client_id,
        team.transcript_id,
        team.intake_id,
        team.job_id,
        team.profile_id,
        team.draft_id,
    }


def views(team):
    """Every view of the team's own data, as (who, what, response), for the roles
    whose gate allows it: jobs are staff-only, profiles and reviews reviewer-only.
    Jobs and profiles have no list endpoint, so they are opened by ID."""
    staff, reviewer = team.staff, team.reviewer
    job = f"/api/v1/clients/{team.client_id}/onboarding-jobs/{team.job_id}"
    return [
        ("staff", "client list", staff.get("/api/v1/clients")),
        ("reviewer", "client list", reviewer.get("/api/v1/clients")),
        ("staff", "documents", staff.get(docs(team))),
        ("reviewer", "documents", reviewer.get(docs(team))),
        ("staff", "job", staff.get(job)),
        ("reviewer", "profile versions", reviewer.get(f"{profile(team)}/versions")),
        ("reviewer", "review inbox", reviewer.get("/api/v1/reviews")),
        ("reviewer", "review draft", reviewer.get(review(team))),
    ]


def test_criterion_1_user_a_sees_only_client_a(story):
    a = story.a
    seen = {(who, what): response for who, what, response in views(a)}
    for (who, what), response in seen.items():
        assert response.status_code == 200, (who, what, response.text)
    body = {key: response.json() for key, response in seen.items()}

    for who in ("staff", "reviewer"):
        assert [c["id"] for c in body[who, "client list"]] == [a.client_id]
        assert {d["id"] for d in body[who, "documents"]} == {
            a.transcript_id,
            a.intake_id,
        }
    assert {v["client_profile_id"] for v in body["reviewer", "profile versions"]} == {
        a.profile_id
    }
    assert body["staff", "job"]["client_id"] == a.client_id
    assert [item["version_id"] for item in body["reviewer", "review inbox"]] == [
        a.draft_id
    ]
    draft = body["reviewer", "review draft"]
    assert draft["client"]["id"] == a.client_id
    assert {d["id"] for d in draft["documents"]} == {a.transcript_id, a.intake_id}


def test_criterion_1_no_view_of_user_a_mentions_client_b(story):
    """A stricter check than the lists above: none of Client B's IDs, nor its name,
    appears anywhere in any response User A gets."""
    for who, what, response in views(story.a):
        assert response.status_code == 200, (who, what, response.text)
        leaked = {value for value in identifiers(story.b) if value in response.text}
        assert not leaked, (who, what, leaked)


def test_criterion_1_user_a_cannot_open_the_audit_log(story):
    """The audit log is admin-only (#71), so it shows User A nothing at all."""
    for http in (story.a.staff, story.a.reviewer):
        response = http.get(AUDIT)
        assert response.status_code == 403, response.text


def records(team):
    """One URL per kind of the client's records, as (role allowed to open it, URL)."""
    return [
        ("staff", f"/api/v1/clients/{team.client_id}"),
        ("reviewer", f"/api/v1/clients/{team.client_id}"),
        ("reviewer", docs(team)),
        ("reviewer", f"{docs(team)}/{team.transcript_id}"),
        ("reviewer", f"{docs(team)}/{team.transcript_id}/text"),
        ("staff", f"/api/v1/clients/{team.client_id}/onboarding-jobs/{team.job_id}"),
        ("reviewer", f"{profile(team)}/versions"),
        ("reviewer", review(team)),
    ]


def test_criterion_2_client_b_records_opened_by_id_are_not_found(story):
    for who, url in records(story.b):
        # The record exists: the admin opens it.
        assert story.admin.get(url).status_code == 200, url
        response = getattr(story.a, who).get(url)
        assert response.status_code == 404, (who, url, response.text)


def test_criterion_2_client_b_ids_under_client_a_paths_are_not_found(story):
    """An assigned client or profile in the path must not unlock B's records."""
    a, b = story.a, story.b
    job = f"/api/v1/clients/{a.client_id}/onboarding-jobs/{b.job_id}"
    draft = f"/api/v1/reviews/profiles/{a.profile_id}/versions/{b.draft_id}"

    assert a.staff.get(job).status_code == 404
    assert a.reviewer.get(draft).status_code == 404


def test_criterion_2_user_a_cannot_change_client_b_draft(story, db_session):
    a, b = story.a, story.b
    draft_before = story.admin.get(review(b)).json()["version"]
    before = counts(db_session)
    attempts = [
        ("POST", f"{review(b)}/edits", {"changes": {"name": "Wrong client"}}),
        ("POST", f"{review(b)}/reject", {"reason": "Wrong client."}),
        ("POST", f"{review(b)}/approve", None),
        ("POST", f"{profile(b)}/versions/{b.draft_id}/approve", None),
        ("PUT", profile(b), {"name": "Wrong client"}),
        # B's draft under A's own profile.
        (
            "POST",
            f"/api/v1/reviews/profiles/{a.profile_id}/versions/{b.draft_id}/approve",
            None,
        ),
    ]

    for method, url, body in attempts:
        response = a.reviewer.request(method, url, json=body)
        assert response.status_code == 404, (method, url, response.text)

    db_session.expire_all()
    assert counts(db_session) == before
    assert story.admin.get(review(b)).json()["version"] == draft_before


def test_criterion_3_admin_sees_both_clients(story):
    admin, a, b = story.admin, story.a, story.b

    clients = admin.get("/api/v1/clients").json()
    inbox = admin.get("/api/v1/reviews").json()
    audit = admin.get(AUDIT)

    assert {c["id"] for c in clients} == {a.client_id, b.client_id}
    assert {item["version_id"] for item in inbox} == {a.draft_id, b.draft_id}
    for team in (a, b):
        documents = admin.get(docs(team)).json()
        assert {d["id"] for d in documents} == {team.transcript_id, team.intake_id}
        draft = admin.get(review(team)).json()
        assert draft["client"]["id"] == team.client_id
    # Both clients' grants, uploads and jobs are in the log.
    assert audit.status_code == 200, audit.text
    logged = {event["client_id"] for event in audit.json()["items"]}
    assert {a.client_id, b.client_id} <= logged


def test_revoking_access_removes_client_a_from_user_a(story):
    admin, a, b = story.admin, story.a, story.b
    for user in (a.staff_user, a.reviewer_user):
        revoked = admin.delete(f"/api/v1/users/{user.id}/clients/{a.client_id}")
        assert revoked.status_code == 204, revoked.text

    for http in (a.staff, a.reviewer):
        assert http.get("/api/v1/clients").json() == []
    assert a.reviewer.get("/api/v1/reviews").json() == []
    for who, url in records(a):
        response = getattr(a, who).get(url)
        assert response.status_code == 404, (who, url, response.text)
    # Client B's team keeps its access.
    assert [c["id"] for c in b.reviewer.get("/api/v1/clients").json()] == [b.client_id]
