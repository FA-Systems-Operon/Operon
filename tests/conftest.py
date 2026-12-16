"""Shared test setup: a separate Postgres test database and temporary file storage.

Tests never touch the dev database (operon). They use TEST_DATABASE_URL, which
defaults to an operon_test database on the compose "db" service (see .env.example).
"""

import hashlib
import os
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, make_url, select, text

# Lets tests import the app as "src...", since the package lives in backend/src.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql://operon:change-me@localhost:5432/operon_test",
)

# Safety check: refuse to run (and wipe tables) against a non-test database.
if not (make_url(TEST_DATABASE_URL).database or "").endswith("_test"):
    raise RuntimeError("TEST_DATABASE_URL must point to a *_test database")

# Must be set before importing src: src.config reads DATABASE_URL at import time,
# so this makes the app's own engine point at the test database. This applies to
# every test, including test_api.py and test_config.py.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
# The job worker thread would pick up other tests' jobs; tests that need it
# start it themselves (#37).
os.environ["BACKGROUND_WORKER_ENABLED"] = "false"

import pytest
from fastapi.testclient import TestClient

from src.auth import create_user, current_user
from src.db import Base, SessionLocal, engine, get_db
from src.main import app
from src.models import (
    Client,
    ClientAccess,
    ClientProfile,
    ClientProfileVersion,
    DocumentKind,
    JobStatus,
    OnboardingJob,
    Playbook,
    PlaybookVersion,
    ReviewStatus,
    Role,
    SourceDocument,
    User,
)
from src.storage import LocalFileStorage, get_storage


def _create_test_database() -> None:
    """Create the test database if it doesn't exist (compose only creates operon_dev)."""
    url = make_url(engine.url)
    # CREATE DATABASE can't run inside a transaction, hence AUTOCOMMIT.
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"),
            {"name": url.database},
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def database():
    """Create all tables once for the whole test run, and drop them at the end."""
    _create_test_database()
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def db_session(database):
    """A session shared by the test and the app, so both see the same data."""
    session = SessionLocal()
    yield session
    session.close()
    # Empty every table so each test starts from a clean database.
    with engine.begin() as conn:
        tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
        # The test database is disposable. Keep the trigger enabled during tests.
        conn.execute(
            text("ALTER TABLE audit_events DISABLE TRIGGER audit_events_no_truncate")
        )
        conn.execute(text(f"TRUNCATE {tables}"))
        conn.execute(
            text("ALTER TABLE audit_events ENABLE TRIGGER audit_events_no_truncate")
        )


@pytest.fixture
def storage(tmp_path):
    """File storage in a fresh temporary folder for each test."""
    return LocalFileStorage(tmp_path)


@pytest.fixture
def signed_in_user(db_session):
    user = User(
        email=f"{uuid.uuid4()}@example.test",
        display_name="Synthetic admin",
        password_hash="unused",
        role=Role.ADMIN,
    )
    db_session.add(user)
    db_session.commit()
    return user


@pytest.fixture
def client(db_session, storage, signed_in_user):
    """HTTP client for the app, with the database and storage swapped for test ones."""
    app.dependency_overrides[current_user] = lambda: signed_in_user
    app.dependency_overrides[get_db] = lambda: db_session
    app.dependency_overrides[get_storage] = lambda: storage
    # Not using "with TestClient(app)", so the app's startup create_all doesn't
    # run; the database fixture above already created the tables.
    yield TestClient(app)
    app.dependency_overrides.clear()


TEST_PASSWORD = "correct horse battery staple"


@pytest.fixture
def sign_in(client, db_session):
    """Return a TestClient signed in as a new user of that role, plus the user.

    It logs in for real, so the session cookie and CSRF header are both checked;
    the CSRF header is sent on every request. Uses the same test overrides as client.
    """

    # Session tests must exercise the real authentication dependency.
    app.dependency_overrides.pop(current_user, None)

    def as_role(role=Role.REVIEWER):
        user = create_user(
            db_session,
            f"{uuid.uuid4().hex[:12]}@example.test",
            "Test User",
            TEST_PASSWORD,
            role,
        )
        signed_in = TestClient(app)
        response = signed_in.post(
            "/api/v1/auth/login",
            json={"email": user.email, "password": TEST_PASSWORD},
        )
        assert response.status_code == 200, response.text
        signed_in.headers["X-CSRF-Token"] = signed_in.cookies.get("operon_csrf")
        return signed_in, user

    return as_role


@pytest.fixture
def client_assignees():
    """IDs of users that client_factory assigns to every client it creates."""
    return []


@pytest.fixture
def assign_all_clients(db_session, client_assignees):
    """Assign a user to every client in the test, including ones created later.

    Non-admins only reach assigned clients (#149). Tests of other behaviour use this
    so that check stays out of the way; tests/test_client_scope.py covers it.
    """

    def assign(user):
        client_assignees.append(user.id)
        db_session.add_all(
            ClientAccess(user_id=user.id, client_id=client_id)
            for client_id in db_session.scalars(select(Client.id))
        )
        db_session.commit()
        return user

    return assign


@pytest.fixture
def reviewer_client(sign_in, assign_all_clients):
    """A TestClient signed in as a reviewer, for endpoints that change drafts."""
    http, user = sign_in(Role.REVIEWER)
    assign_all_clients(user)
    return http


@pytest.fixture
def staff_client(sign_in, assign_all_clients):
    http, user = sign_in(Role.STAFF)
    assign_all_clients(user)
    return http


@pytest.fixture
def client_factory(db_session, client_assignees):
    """Create independent synthetic clients in the isolated test database."""

    def create(name="Demo Client"):
        demo = Client(name=name)
        db_session.add(demo)
        db_session.flush()  # assigns demo.id
        db_session.add_all(
            ClientAccess(user_id=user_id, client_id=demo.id)
            for user_id in client_assignees
        )
        db_session.commit()
        return demo

    return create


@pytest.fixture
def demo_client(client_factory):
    """A client row that documents can be uploaded for."""
    return client_factory()


@pytest.fixture
def stored_document(db_session, storage, demo_client):
    def create(
        data=b"Alice: Hello.  \r\n",
        filename="transcript.txt",
        content_type="application/octet-stream",
        *,
        owner=None,
    ):
        owner = demo_client if owner is None else owner
        document_id = uuid.uuid4()
        key = f"{owner.id}/{document_id}"
        storage.save(key, data)
        document = SourceDocument(
            id=document_id,
            client_id=owner.id,
            original_filename=filename,
            content_type=content_type,
            size_bytes=len(data),
            sha256=hashlib.sha256(data).hexdigest(),
            storage_key=key,
        )
        db_session.add(document)
        db_session.commit()
        return document

    return create


@pytest.fixture
def sample_profile():
    """Fresh illustrative profile data, not a production schema or persisted row."""
    return {
        "business_name": "Demo Client",
        "industry": "Consulting",
        "goals": ["Reduce manual onboarding"],
    }


def _approval_fields(user_id: uuid.UUID | None = None) -> dict:
    """Columns that make a version count as approved. Only for arranging test state;
    the code under test approves through the /approve endpoints."""
    return {
        "status": ReviewStatus.APPROVED,
        "approved_by": user_id or uuid.uuid4(),
        "approved_at": datetime.now(UTC),
    }


@pytest.fixture
def profile_factory(db_session, demo_client, signed_in_user):
    """Create a ClientProfile with its version 1; returns that ClientProfileVersion.

    approved=True pre-approves v1 (skipping the endpoint), so tests can start from
    "a client with an approved profile" and exercise the later steps for real.
    """

    def create(owner=None, *, approved=False, data=None):
        owner = demo_client if owner is None else owner
        profile = ClientProfile(client_id=owner.id)
        db_session.add(profile)
        db_session.flush()
        version = ClientProfileVersion(
            client_profile_id=profile.id,
            version_number=1,
            data=data or {},
            **(_approval_fields(signed_in_user.id) if approved else {}),
        )
        db_session.add(version)
        db_session.commit()
        return version

    return create


@pytest.fixture
def playbook_factory(db_session):
    """Create a Playbook with its version 1; returns that PlaybookVersion."""

    def create(*, approved=False, data=None):
        playbook = Playbook()
        db_session.add(playbook)
        db_session.flush()
        version = PlaybookVersion(
            playbook_id=playbook.id,
            version_number=1,
            data=data or {},
            **(_approval_fields() if approved else {}),
        )
        db_session.add(version)
        db_session.commit()
        return version

    return create


class OperonApi:
    """The HTTP calls the staleness tests act through. Every id argument may be a
    UUID, a str, or None, so ORM rows and JSON responses can be passed alike."""

    def __init__(self, http, reviewer_id, admin_http, admin_id):
        # Profiles and artifacts go through a signed-in reviewer; playbooks are
        # admin-only (#245). Approval records whoever is signed in.
        self.http = http
        self.reviewer = str(reviewer_id)
        self.admin_http = admin_http
        self.admin = str(admin_id)

    @staticmethod
    def _s(value):
        return None if value is None else str(value)

    def new_profile_version(self, profile_id, data=None):
        r = self.http.put(
            f"/api/v1/client-profiles/{profile_id}", json=data or {"k": "v"}
        )
        assert r.status_code == 200, r.text
        return r.json()

    def approve_profile(self, profile_id, version_id):
        """Approving saves the draft as a new approved version; the response
        carries it under "version"."""
        return self.http.post(
            f"/api/v1/client-profiles/{profile_id}/versions/{version_id}/approve"
        )

    def new_playbook_version(self, playbook_id):
        r = self.admin_http.put(f"/api/v1/playbooks/{playbook_id}", json={"rule": "x"})
        assert r.status_code == 200, r.text
        return r.json()

    def approve_playbook(self, playbook_id, version_id):
        return self.admin_http.post(
            f"/api/v1/playbooks/{playbook_id}/versions/{version_id}/approve"
        )

    def artifact(
        self,
        client_id,
        profile_version_id,
        playbook_version_id=None,
        kind="campaign_brief",
    ):
        return self.http.post(
            "/api/v1/artifacts",
            json={
                "client_id": self._s(client_id),
                "kind": kind,
                "client_profile_version_id": self._s(profile_version_id),
                "playbook_version_id": self._s(playbook_version_id),
                "data": {"headline": "hello"},
            },
        )

    def new_artifact_version(
        self, artifact_id, profile_version_id, playbook_version_id=None
    ):
        return self.http.post(
            f"/api/v1/artifacts/{artifact_id}/versions",
            json={
                "client_profile_version_id": self._s(profile_version_id),
                "playbook_version_id": self._s(playbook_version_id),
                "data": {"headline": "regenerated"},
            },
        )

    def approve_artifact(self, artifact_id, version_id):
        return self.http.post(
            f"/api/v1/artifacts/{artifact_id}/versions/{version_id}/approve"
        )

    def history(self, artifact_id) -> list[dict]:
        r = self.http.get(f"/api/v1/artifacts/{artifact_id}/versions")
        assert r.status_code == 200, r.text
        return r.json()

    def stale(self, client_id=None) -> list[dict]:
        params = {"client_id": str(client_id)} if client_id else {}
        r = self.http.get("/api/v1/artifacts/stale", params=params)
        assert r.status_code == 200, r.text
        return r.json()


@pytest.fixture
def api(sign_in, assign_all_clients):
    http, reviewer = sign_in(Role.REVIEWER)
    assign_all_clients(reviewer)
    admin_http, admin = sign_in(Role.ADMIN)
    return OperonApi(http, reviewer.id, admin_http, admin.id)


@pytest.fixture
def make_pair(db_session, stored_document, demo_client):
    """A stored transcript and intake for a client, plus a pending onboarding job
    pinned to them (#36). Returns the OnboardingJob."""

    def create(owner=None, *, status=JobStatus.PENDING):
        owner = owner or demo_client
        transcript = stored_document(
            data=b"Maya Chen: I need more bookings.", owner=owner
        )
        intake = stored_document(data=b"Contact name: Maya Chen", owner=owner)
        transcript.kind = DocumentKind.TRANSCRIPT
        intake.kind = DocumentKind.INTAKE
        job = OnboardingJob(
            client_id=owner.id,
            transcript_document_id=transcript.id,
            intake_document_id=intake.id,
            status=status,
        )
        db_session.add(job)
        db_session.commit()
        return job

    return create
