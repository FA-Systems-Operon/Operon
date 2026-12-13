"""Role-based access tests for every endpoint.

ASSUMPTIONS (adjust the imports/fixtures to match your project):
  * `src.main.app` is the FastAPI app.
  * A `db` fixture yields a SQLAlchemy Session, and the app's `get_db` dependency is
    overridden to use that same session (so rows created here are visible to requests).
  * Test database is rolled back/cleaned between tests.

How the matrix works:
  * Every request sends an empty JSON body and made-up IDs. FastAPI resolves the auth
    dependencies BEFORE validating the body or looking anything up, so:
        - a role that is NOT allowed always gets 403
        - an allowed role gets anything EXCEPT 401/403 (usually 404 or 422)
    We never assert on the exact "allowed" status because the IDs are fake.
  * Requests go through the real /auth/login so sessions and CSRF are exercised.
"""

import uuid
from collections import defaultdict

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import select

from src import auth
from src.ai import ProviderConfigError
from src.main import app
from src.models import Role, User

PASSWORD = "a-long-test-password"
FAKE = "00000000-0000-0000-0000-000000000001"

ADMIN = frozenset({"admin"})
REVIEWER_GATE = frozenset({"admin", "reviewer"})  # ReviewerUser
STAFF_GATE = frozenset({"admin", "staff"})  # StaffUser
RECORD_GATE = frozenset({"admin", "reviewer", "staff"})  # RecordUser

ROLES = ["viewer", "staff", "reviewer", "admin"]

# (method, route template exactly as FastAPI declares it, roles allowed)
MATRIX = [
    # --- auth router -----------------------------------------------------------------
    ("POST", "/api/v1/users/invite", ADMIN),
    ("GET", "/api/v1/users", ADMIN),
    ("GET", "/api/v1/users/{user_id}/clients", ADMIN),
    ("PUT", "/api/v1/users/{user_id}/clients/{client_id}", ADMIN),
    ("DELETE", "/api/v1/users/{user_id}/clients/{client_id}", ADMIN),
    # --- clients ---------------------------------------------------------------------
    ("POST", "/api/v1/clients", STAFF_GATE),
    ("GET", "/api/v1/clients", RECORD_GATE),
    ("GET", "/api/v1/clients/{client_id}", RECORD_GATE),
    ("GET", "/api/v1/clients/{client_id}/profile-versions", REVIEWER_GATE),
    # --- documents -------------------------------------------------------------------
    ("GET", "/api/v1/clients/{client_id}/documents", RECORD_GATE),
    ("POST", "/api/v1/clients/{client_id}/documents", STAFF_GATE),
    ("POST", "/api/v1/clients/{client_id}/documents/{document_id}/extract", STAFF_GATE),
    ("GET", "/api/v1/clients/{client_id}/documents/{document_id}/text", RECORD_GATE),
    ("GET", "/api/v1/clients/{client_id}/documents/{document_id}", RECORD_GATE),
    # --- onboarding jobs -------------------------------------------------------------
    ("POST", "/api/v1/clients/{client_id}/onboarding-jobs", STAFF_GATE),
    ("GET", "/api/v1/clients/{client_id}/onboarding-jobs/{job_id}", STAFF_GATE),
    # --- client profiles -------------------------------------------------------------
    ("POST", "/api/v1/client-profiles", STAFF_GATE),
    ("PUT", "/api/v1/client-profiles/{profile_id}", REVIEWER_GATE),
    ("POST", "/api/v1/client-profiles/{profile_id}/source-drafts", STAFF_GATE),
    ("GET", "/api/v1/client-profiles/{profile_id}/versions", REVIEWER_GATE),
    ("GET", "/api/v1/client-profiles/{profile_id}/latest-approved", RECORD_GATE),
    (
        "POST",
        "/api/v1/client-profiles/{profile_id}/versions/{version_id}/approve",
        REVIEWER_GATE,
    ),
    # --- playbooks (admin only) ------------------------------------------------------
    ("POST", "/api/v1/playbooks", STAFF_GATE),
    ("PUT", "/api/v1/playbooks/{playbook_id}", REVIEWER_GATE),
    ("GET", "/api/v1/playbooks/{playbook_id}/versions", REVIEWER_GATE),
    ("GET", "/api/v1/playbooks/{playbook_id}/latest-approved", REVIEWER_GATE),
    (
        "POST",
        "/api/v1/playbooks/{playbook_id}/versions/{version_id}/approve",
        REVIEWER_GATE,
    ),
    # --- artifacts (admin only) ------------------------------------------------------
    ("POST", "/api/v1/artifacts", REVIEWER_GATE),
    ("POST", "/api/v1/artifacts/{artifact_id}/versions", REVIEWER_GATE),
    ("GET", "/api/v1/artifacts/{artifact_id}/versions", REVIEWER_GATE),
    ("GET", "/api/v1/artifacts/stale", REVIEWER_GATE),
    (
        "POST",
        "/api/v1/artifacts/{artifact_id}/versions/{version_id}/approve",
        REVIEWER_GATE,
    ),
    # --- reviews ---------------------------------------------------------------------
    ("GET", "/api/v1/reviews", REVIEWER_GATE),
    (
        "GET",
        "/api/v1/reviews/profiles/{profile_id}/versions/{version_id}",
        REVIEWER_GATE,
    ),
    (
        "POST",
        "/api/v1/reviews/profiles/{profile_id}/versions/{version_id}/edits",
        REVIEWER_GATE,
    ),
    (
        "POST",
        "/api/v1/reviews/profiles/{profile_id}/versions/{version_id}/reject",
        REVIEWER_GATE,
    ),
    (
        "POST",
        "/api/v1/reviews/profiles/{profile_id}/versions/{version_id}/approve",
        REVIEWER_GATE,
    ),
    # --- audit log -------------------------------------------------------------------
    ("GET", "/api/v1/audit-events", ADMIN),
    # --- status and model diagnostics --------------------------------------------------
    ("GET", "/api/v1/status", ADMIN),
    ("GET", "/api/v1/ollama/test", ADMIN),
]

# Any signed-in user, including Viewer (Viewer "can sign in").
SIGNED_IN_ONLY = [
    ("POST", "/api/v1/auth/logout"),
    ("GET", "/api/v1/me"),
]

# Must work without a session.
PUBLIC = [
    ("GET", "/health"),
    ("POST", "/api/v1/auth/login"),
    ("POST", "/api/v1/auth/accept-invite"),
]


def fill(template: str) -> str:
    """Replace every {placeholder} with a fake UUID."""
    return template.format_map(defaultdict(lambda: FAKE))


def _id(item) -> str:
    return f"{item[0]} {item[1]}"


# --- fixtures ---------------------------------------------------------------------------


@pytest.fixture
def client_as(db_session):
    """Return make(role) -> a TestClient signed in as a fresh user with that role."""

    def make(role: str) -> TestClient:
        email = f"{role}-{uuid.uuid4().hex[:8]}@example.com"
        auth.create_user(db_session, email, role.title(), PASSWORD, Role[role.upper()])
        # raise_server_exceptions=False: a 500 from a fake-ID lookup shouldn't crash the test.
        client = TestClient(app, raise_server_exceptions=False)
        response = client.post(
            "/api/v1/auth/login", json={"email": email, "password": PASSWORD}
        )
        assert response.status_code == 200, response.text
        # The session cookie is stored by the client; CSRF must be sent as a header too.
        client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        client.email = email
        return client

    return make


@pytest.fixture
def anon_client(db_session):
    return TestClient(app, raise_server_exceptions=False)


# fake ollama
@pytest.fixture(autouse=True)
def no_real_model_calls(monkeypatch):
    def fail_fast():
        raise ProviderConfigError("stubbed in tests")

    monkeypatch.setattr("src.main.get_provider", fail_fast)
    monkeypatch.setattr("src.main.check_ollama", lambda: {"status": "stubbed"})


# --- the matrix -------------------------------------------------------------------------


@pytest.mark.parametrize("item", MATRIX, ids=_id)
@pytest.mark.parametrize("role", ROLES)
def test_role_matrix(item, role, client_as):
    method, template, allowed = item
    response = client_as(role).request(method, fill(template), json={})
    if role in allowed:
        assert response.status_code not in (401, 403), (
            f"{role} should be allowed on {method} {template}, got {response.status_code}"
        )
    else:
        assert response.status_code == 403, (
            f"{role} should be denied on {method} {template}, got {response.status_code}"
        )


@pytest.mark.parametrize("item", SIGNED_IN_ONLY, ids=_id)
def test_signed_in_only_routes(item, client_as):
    method, template = item
    for role in ROLES:  # Viewer included
        response = client_as(role).request(method, template, json={})
        assert response.status_code not in (401, 403), f"{role}: {response.status_code}"


@pytest.mark.parametrize("item", PUBLIC, ids=_id)
def test_public_routes_need_no_session(item, anon_client):
    method, template = item
    # An empty body fails validation (422); the point is it is not 401/403.
    response = anon_client.request(method, template, json={})
    assert response.status_code not in (401, 403)


# --- deny by default --------------------------------------------------------------------


def _declared_routes(application: FastAPI) -> set[tuple[str, str]]:
    """Find application HTTP routes, even if they are hidden from OpenAPI."""
    return {
        (method, route.path_format)
        for route in iter_route_contexts(application.routes)
        # The framework's generated documentation uses Starlette Route objects.
        if isinstance(route.original_route, APIRoute) and route.path_format is not None
        for method in route.methods or ()
    }


def _assert_private_routes_require_session(application: FastAPI) -> None:
    client = TestClient(
        application, raise_server_exceptions=False, follow_redirects=False
    )
    failures = []
    for method, template in sorted(_declared_routes(application) - set(PUBLIC)):
        response = client.request(method, fill(template), json={})
        if response.status_code != 401:
            failures.append(f"{method} {template} returned {response.status_code}")
    assert not failures, "Expected 401 without a session:\n" + "\n".join(failures)


def test_every_private_route_requires_session():
    """A newly registered private route must reject anonymous requests."""
    _assert_private_routes_require_session(app)


def test_session_check_catches_hidden_unprotected_route():
    example_app = FastAPI()
    router = APIRouter()
    nested = APIRouter()

    @nested.get("/example", include_in_schema=False)
    def example():
        return {"ok": True}

    router.include_router(nested, prefix="/nested")
    example_app.include_router(router, prefix="/probe")

    with pytest.raises(AssertionError, match="GET /probe/nested/example returned 200"):
        _assert_private_routes_require_session(example_app)


def test_every_route_is_listed_in_this_file():
    """Adding an endpoint without adding it to the matrix fails here."""
    covered = {(m, p) for m, p, _ in MATRIX} | set(SIGNED_IN_ONLY) | set(PUBLIC)
    declared = _declared_routes(app)
    assert declared - covered == set(), (
        f"routes missing from the matrix: {sorted(declared - covered)}"
    )
    assert covered - declared == set(), (
        f"matrix rows with no matching route: {sorted(covered - declared)}"
    )


# --- behaviours tied to auth.py ---------------------------------------------------------


def test_authorization_runs_before_validation(client_as):
    """Viewer sending a schema-invalid body gets 403, not 422."""
    viewer = client_as("viewer")
    response = viewer.post(
        f"/api/v1/clients/{FAKE}/onboarding-jobs",
        json={"transcript_document_id": "not-a-uuid"},
    )
    assert response.status_code == 403


def test_authorization_runs_before_lookup(client_as):
    """Staff hitting a reviewer endpoint with a nonexistent id gets 403, not 404."""
    staff = client_as("staff")
    response = staff.get(f"/api/v1/reviews/profiles/{FAKE}/versions/{FAKE}")
    assert response.status_code == 403


def test_valid_role_without_csrf_header_is_rejected(client_as):
    admin = client_as("admin")
    del admin.headers["X-CSRF-Token"]
    response = admin.post("/api/v1/playbooks", json={})
    assert response.status_code == 403
    assert "CSRF" in response.json()["detail"]


def test_csrf_header_not_matching_cookie_is_rejected(client_as):
    admin = client_as("admin")
    admin.headers["X-CSRF-Token"] = "not-the-real-token"
    assert admin.post("/api/v1/playbooks", json={}).status_code == 403


def test_safe_methods_do_not_need_csrf(client_as):
    admin = client_as("admin")
    del admin.headers["X-CSRF-Token"]
    assert admin.get("/api/v1/clients").status_code == 200


def test_deactivated_user_loses_access_immediately(client_as, db_session):
    admin = client_as("admin")
    assert admin.get("/api/v1/me").status_code == 200
    user = db_session.execute(
        select(User).where(User.email == admin.email)
    ).scalar_one()
    user.is_active = False
    db_session.commit()
    assert admin.get("/api/v1/me").status_code == 401


def test_role_change_applies_on_next_request(client_as, db_session):
    viewer = client_as("viewer")
    assert viewer.get("/api/v1/clients").status_code == 403
    user = db_session.execute(
        select(User).where(User.email == viewer.email)
    ).scalar_one()
    user.role = Role.ADMIN
    db_session.commit()
    assert viewer.get("/api/v1/clients").status_code == 200  # no new login needed


def test_logout_revokes_the_session(client_as):
    admin = client_as("admin")
    assert admin.post("/api/v1/auth/logout").status_code == 204
    assert admin.get("/api/v1/me").status_code == 401


def test_require_role_needs_at_least_one_role():
    with pytest.raises(ValueError):
        auth.require_role()
