# AI contribution: 50% or more

"""Tests for the client-scoped profile version history endpoint."""

import uuid

import pytest

from src.models import ClientAccess, ClientProfileVersion, Role


def history_url(client_id):
    return f"/api/v1/clients/{client_id}/profile-versions"


def test_returns_versions_in_order(client, db_session, demo_client, profile_factory):
    first = profile_factory(demo_client, approved=True)

    second = ClientProfileVersion(
        client_profile_id=first.client_profile_id,
        version_number=2,
        data={"name": "Updated profile"},
    )

    db_session.add(second)
    db_session.commit()

    response = client.get(history_url(demo_client.id))

    assert response.status_code == 200

    versions = response.json()

    assert len(versions) == 2
    assert [v["version_number"] for v in versions] == [1, 2]
    assert [v["status"] for v in versions] == ["approved", "draft"]
    assert versions[0]["id"] == str(first.id)
    assert versions[1]["id"] == str(second.id)


def test_returns_multiple_profiles_for_one_client(client, demo_client, profile_factory):
    first = profile_factory(demo_client)
    second = profile_factory(demo_client)

    response = client.get(history_url(demo_client.id))

    assert response.status_code == 200

    versions = response.json()

    assert len(versions) == 2
    assert {v["client_profile_id"] for v in versions} == {
        str(first.client_profile_id),
        str(second.client_profile_id),
    }


def test_excludes_versions_from_other_clients(client, client_factory, profile_factory):
    mine = client_factory("Atelier Reno")
    other = client_factory("Hudson Decks")

    mine_version = profile_factory(mine)
    profile_factory(other)

    response = client.get(history_url(mine.id))

    assert response.status_code == 200
    assert [v["id"] for v in response.json()] == [str(mine_version.id)]


def test_returns_empty_list_without_profiles(client, demo_client):
    response = client.get(history_url(demo_client.id))

    assert response.status_code == 200
    assert response.json() == []


def test_unknown_client_returns_404(client):
    response = client.get(history_url(uuid.uuid4()))

    assert response.status_code == 404
    assert response.json()["detail"] == "Client not found"


def test_assigned_reviewer_can_read_versions(
    sign_in, db_session, demo_client, profile_factory
):
    http, user = sign_in(Role.REVIEWER)
    version = profile_factory(demo_client)

    db_session.add(
        ClientAccess(
            user_id=user.id,
            client_id=demo_client.id,
        )
    )
    db_session.commit()

    response = http.get(history_url(demo_client.id))

    assert response.status_code == 200
    assert response.json()[0]["id"] == str(version.id)


def test_unassigned_reviewer_cannot_read_versions(
    sign_in, demo_client, profile_factory
):
    http, _ = sign_in(Role.REVIEWER)
    profile_factory(demo_client)

    response = http.get(history_url(demo_client.id))

    assert response.status_code == 404
    assert response.json()["detail"] == "Client not found"


def test_unassigned_client_looks_like_missing_client(sign_in, demo_client):
    http, _ = sign_in(Role.REVIEWER)

    existing = http.get(history_url(demo_client.id))
    missing = http.get(history_url(uuid.uuid4()))

    assert existing.status_code == missing.status_code == 404
    assert existing.json() == missing.json()


def test_admin_can_read_without_assignment(sign_in, demo_client, profile_factory):
    http, _ = sign_in(Role.ADMIN)
    version = profile_factory(demo_client)

    response = http.get(history_url(demo_client.id))

    assert response.status_code == 200
    assert response.json()[0]["id"] == str(version.id)


@pytest.mark.parametrize("role", [Role.STAFF, Role.VIEWER])
def test_disallowed_roles_cannot_read_full_history(
    sign_in, db_session, demo_client, role
):
    http, user = sign_in(role)

    db_session.add(
        ClientAccess(
            user_id=user.id,
            client_id=demo_client.id,
        )
    )
    db_session.commit()

    response = http.get(history_url(demo_client.id))

    assert response.status_code == 403


def test_signed_out_user_cannot_read_versions(client, sign_in, demo_client):
    response = client.get(history_url(demo_client.id))

    assert response.status_code == 401
