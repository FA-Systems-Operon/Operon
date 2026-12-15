# AI contribution: 50% or more AI-generated
"""AT 4.4 (#72): completed onboarding and review actions leave attributed events."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from tests.test_onboarding_jobs import (
    SourceAwareProvider,
    combined_draft,
    get_job,
    start_draft,
)

from src.audit import AuditAction
from src.models import AuditEvent, Role


@pytest.mark.parametrize("decision", [AuditAction.APPROVE, AuditAction.REJECT])
def test_onboarding_and_review_record_audit_events(
    db_session, demo_client, monkeypatch, sign_in, assign_all_clients, decision
):
    provider = SourceAwareProvider(combined_draft)
    monkeypatch.setattr("src.onboarding_jobs.get_provider", lambda: provider)
    staff_http, staff = sign_in(Role.STAFF)
    reviewer_http, reviewer = sign_in(Role.REVIEWER)
    assign_all_clients(staff)
    assign_all_clients(reviewer)

    started_at = datetime.now(UTC)
    transcript, intake, started = start_draft(staff_http, demo_client)
    job = get_job(staff_http, demo_client, started)
    assert job["status"] == "succeeded", job["error"]

    profile_id = uuid.UUID(job["result_profile_id"])
    draft_id = uuid.UUID(job["result_version_id"])
    url = f"/api/v1/reviews/profiles/{profile_id}/versions/{draft_id}/{decision}"
    if decision == AuditAction.APPROVE:
        result = reviewer_http.post(url)
        assert result.status_code == 201, result.text
        decision_version_id = uuid.UUID(result.json()["version"]["id"])
        assert decision_version_id != draft_id
    else:
        result = reviewer_http.post(
            url, json={"reason": "Client needs to confirm details"}
        )
        assert result.status_code == 200, result.text
        decision_version_id = uuid.UUID(result.json()["id"])
        assert decision_version_id == draft_id
    finished_at = datetime.now(UTC)

    upload_events = tuple(
        (
            AuditAction.UPLOAD,
            staff.id,
            "source_document",
            uuid.UUID(document["id"]),
            None,
        )
        for document in (transcript, intake)
    )
    expected_events = (
        *upload_events,
        (
            AuditAction.JOB_STARTED,
            staff.id,
            "onboarding_job",
            uuid.UUID(job["id"]),
            None,
        ),
        (
            AuditAction.DRAFT_CREATED,
            staff.id,
            "client_profile",
            profile_id,
            draft_id,
        ),
        (decision, reviewer.id, "client_profile", profile_id, decision_version_id),
    )
    audit_url = "/api/v1/audit-events"
    admin_http, _ = sign_in(Role.ADMIN)
    viewer_http, _ = sign_in(Role.VIEWER)
    history = admin_http.get(audit_url)
    assert history.status_code == 200, history.text
    visible_events = {item["id"]: item for item in history.json()["items"]}
    assert reviewer_http.get(audit_url).status_code == 403
    assert viewer_http.get(audit_url).status_code == 403

    for action, actor_id, object_type, object_id, version_id in expected_events:
        event = db_session.scalars(
            select(AuditEvent).where(
                AuditEvent.action == action, AuditEvent.object_id == object_id
            )
        ).one()
        assert event.actor_id == actor_id
        assert event.object_type == object_type
        assert event.version_id == version_id
        assert started_at <= event.created_at <= finished_at
        visible = visible_events[str(event.id)]
        assert visible["action"] == action
        assert visible["actor_id"] == str(actor_id)
        assert datetime.fromisoformat(visible["created_at"]) == event.created_at
