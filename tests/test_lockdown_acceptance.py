# AI contribution: 50% or more
"""AT 5.7 (#250), steps 1 and 3: approvals are locked down.

Given a playbook draft and an artifact draft, when someone who is not signed in
tries to approve them, then both requests are refused and nothing is approved.
Given a signed-in viewer who can see the client, when they try the same, then
both requests are refused and nothing is approved.
"""

from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from src.auth import current_user
from src.main import app
from src.models import Artifact, ArtifactVersion, Role


@pytest.fixture
def drafts(db_session, demo_client, profile_factory, playbook_factory):
    """A playbook draft and an artifact draft, neither approved yet."""
    playbook = playbook_factory()
    # An artifact is made from an approved profile, so approve that first.
    profile = profile_factory(approved=True)
    artifact = Artifact(client_id=demo_client.id, kind="campaign_brief")
    db_session.add(artifact)
    db_session.flush()
    artifact_version = ArtifactVersion(
        artifact_id=artifact.id,
        version_number=1,
        client_profile_version_id=profile.id,
        data={"headline": "Winter promo"},
    )
    db_session.add(artifact_version)
    db_session.commit()
    return SimpleNamespace(playbook=playbook, artifact=artifact_version)


def approve_urls(drafts):
    """The two approve routes, for the playbook draft and the artifact draft."""
    playbook, artifact = drafts.playbook, drafts.artifact
    return [
        f"/api/v1/playbooks/{playbook.playbook_id}/versions/{playbook.id}/approve",
        f"/api/v1/artifacts/{artifact.artifact_id}/versions/{artifact.id}/approve",
    ]


def assert_nothing_approved(db_session, drafts):
    """Reload both drafts from the database: neither may have been approved."""
    for version in (drafts.playbook, drafts.artifact):
        db_session.refresh(version)
        assert version.approved_at is None
        assert version.approved_by is None


@pytest.fixture
def signed_out(client):
    """An HTTP client with no session at all.

    The client fixture pretends everyone is signed in as an admin; removing that
    override puts the real sign-in check back. So new app has no session cookie 
    """
    app.dependency_overrides.pop(current_user, None)
    return TestClient(app)


def test_approve_without_signing_in_is_refused(
    signed_out, db_session, drafts, signed_in_user
):
    for url in approve_urls(drafts):
        # Even naming a real user as the approver must not help.
        response = signed_out.post(url, json={"approved_by": str(signed_in_user.id)})
        assert response.status_code == 401, (url, response.text)

    assert_nothing_approved(db_session, drafts)


def test_step_3_a_viewer_cannot_approve(
    sign_in, assign_all_clients, db_session, drafts
):
    http, viewer = sign_in(Role.VIEWER)
    # Give the viewer access to the client, so the refusal can only come from their viewer role
    assign_all_clients(viewer)

    for url in approve_urls(drafts):
        response = http.post(url, json={"approved_by": str(viewer.id)})
        assert response.status_code == 403, (url, response.text)

    assert_nothing_approved(db_session, drafts)
