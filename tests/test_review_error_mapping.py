# AI contribution: 50% or more AI-generated

"""#262 Pin how the three review routes map errors, before they share a helper.

Every failure must give the same status and detail, leave no new version and no
audit event, and an unexpected failure must roll back the whole action.
"""

import uuid
from copy import deepcopy

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from src.approvals import NOT_LATEST
from src.models import AuditEvent, ClientProfileVersion, ReviewStatus

DRAFT = {"name": "Maya Chen", "needs": ["More bookings"], "goals": ["Fill winter"]}

# route -> (url suffix, request body); a fresh body per call keeps tests independent.
ROUTES = {
    "edits": ("edits", {"changes": {"name": "Corrected"}}),
    "reject": ("reject", {"reason": "Wrong client"}),
    "approve": ("approve", None),
}
STALE_DETAIL = "Draft changed or is no longer editable. Reload it."


@pytest.fixture
def client(reviewer_client):
    return reviewer_client


@pytest.fixture
def make_draft(db_session, profile_factory):
    """An open draft (v2) with the given data, on top of the empty v1 placeholder."""

    def create(data):
        placeholder = profile_factory()
        version = ClientProfileVersion(
            client_profile_id=placeholder.client_profile_id,
            version_number=2,
            status=ReviewStatus.IN_REVIEW,
            data=data,
        )
        db_session.add(version)
        db_session.commit()
        return version

    return create


@pytest.fixture
def draft(make_draft):
    return make_draft(deepcopy(DRAFT))


def post(client, route, version, *, profile_id=None, version_id=None, body=None):
    suffix, default_body = ROUTES[route]
    body = body or default_body
    url = (
        f"/api/v1/reviews/profiles/{profile_id or version.client_profile_id}"
        f"/versions/{version_id or version.id}/{suffix}"
    )
    return client.post(url, json=body) if body else client.post(url)


def snapshot(db, version):
    """Version rows (with status and data) and the audit event count."""
    db.expire_all()
    rows = db.execute(
        select(
            ClientProfileVersion.version_number,
            ClientProfileVersion.status,
            ClientProfileVersion.data,
        )
        .where(ClientProfileVersion.client_profile_id == version.client_profile_id)
        .order_by(ClientProfileVersion.version_number)
    ).all()
    return [tuple(r) for r in rows], db.scalar(select(func.count(AuditEvent.id)))


@pytest.mark.parametrize("route", ROUTES)
def test_unknown_version_is_404_with_detail_and_writes_nothing(
    client, db_session, draft, route
):
    before = snapshot(db_session, draft)
    response = post(client, route, draft, version_id=uuid.uuid4())
    assert response.status_code == 404
    assert response.json() == {"detail": "Profile version not found"}
    assert snapshot(db_session, draft) == before


@pytest.mark.parametrize("route", ROUTES)
def test_unknown_profile_is_404_with_detail_and_writes_nothing(
    client, db_session, draft, route
):
    before = snapshot(db_session, draft)
    response = post(client, route, draft, profile_id=uuid.uuid4())
    assert response.status_code == 404
    assert response.json() == {"detail": "Client profile not found"}
    assert snapshot(db_session, draft) == before


@pytest.mark.parametrize("route", ROUTES)
def test_stale_draft_is_409_with_detail_and_writes_nothing(
    client, db_session, draft, route
):
    db_session.add(
        ClientProfileVersion(
            client_profile_id=draft.client_profile_id, version_number=3, data=DRAFT
        )
    )
    db_session.commit()
    before = snapshot(db_session, draft)
    response = post(client, route, draft)
    assert response.status_code == 409
    # Approve gives the shared approval service's answer (#245).
    detail = NOT_LATEST if route == "approve" else STALE_DETAIL
    assert response.json() == {"detail": detail}
    assert snapshot(db_session, draft) == before


@pytest.mark.parametrize(
    ("route", "data", "changes", "detail"),
    [
        ("edits", DRAFT, {"nope": "x"}, "Only editable profile fields may be changed"),
        ("edits", DRAFT, {"needs/9": "x"}, "Only existing list items may be changed"),
        (
            "edits",
            DRAFT,
            {"needs/0": None},
            "List edits require an existing text item and nonblank value",
        ),
        ("edits", [], {"name": "x"}, "Draft data must be a JSON object"),
        ("approve", {}, None, "This version has no draft data to approve"),
    ],
)
def test_invalid_draft_is_422_with_detail_and_writes_nothing(
    client, db_session, make_draft, route, data, changes, detail
):
    draft = make_draft(deepcopy(data))
    before = snapshot(db_session, draft)
    body = {"changes": changes} if changes is not None else None
    response = post(client, route, draft, body=body)
    assert response.status_code == 422
    assert response.json() == {"detail": detail}
    assert snapshot(db_session, draft) == before


@pytest.mark.parametrize("body", [{"changes": {}}, {"changes": {"name": "Maya Chen"}}])
def test_unchanged_edit_is_200_and_records_no_audit_event(
    client, db_session, draft, body
):
    before = snapshot(db_session, draft)
    url = (
        f"/api/v1/reviews/profiles/{draft.client_profile_id}/versions/{draft.id}/edits"
    )
    response = client.post(url, json=body)
    assert response.status_code == 200
    assert response.json()["id"] == str(draft.id)
    assert snapshot(db_session, draft) == before


@pytest.mark.parametrize("route", ROUTES)
def test_unexpected_commit_failure_rolls_back_and_re_raises(
    client, db_session, draft, monkeypatch, route
):
    before = snapshot(db_session, draft)

    def fail(*args, **kwargs):
        raise SQLAlchemyError("Simulated storage failure")

    with monkeypatch.context() as patch:
        patch.setattr(db_session, "commit", fail)
        with pytest.raises(SQLAlchemyError):
            post(client, route, draft)
    assert snapshot(db_session, draft) == before
