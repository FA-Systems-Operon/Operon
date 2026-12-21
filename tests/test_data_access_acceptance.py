# AI contribution: 50% or more AI-generated
"""AT 5.5 (#217): each database role can do only what the policy allows,
and stored password hashes include the pepper.

POLICY restates the role table in backend/README.md and src/db_roles.py.
Update it if the roles change.

The password and pepper never appear in output: checks are turned into
booleans before asserting, so don't assert on them directly.
"""

import secrets

import psycopg
import pytest
from argon2 import PasswordHasher, Type, extract_parameters
from argon2.exceptions import VerifyMismatchError
from fastapi.testclient import TestClient
from sqlalchemy import text
from tests.test_db_roles import _connect_as, roles_db

from src.auth import PEPPER_MARKER, verify_password
from src.config import settings
from src.db_roles import SECRET_COLUMNS
from src.main import app
from src.models import Role

# --- criterion 1: each role can do only what the policy allows ------------------------

NEW_CLIENT = "INSERT INTO clients (id, name) VALUES (gen_random_uuid(), 'Synthetic')"
CREATE = "CREATE TABLE at55_scratch (id int)"
ALTER = "ALTER TABLE clients ADD COLUMN at55_extra int"
DROP = "DROP TABLE login_attempts"  # nothing references it

ALLOWED, REFUSED = True, False

# (role, action, SQL, allowed). README: the migrator creates, alters and drops tables;
# the app reads and writes rows only; support reads only, never stored credentials.
POLICY = [
    ("migrator", "create a table", CREATE, ALLOWED),
    ("migrator", "alter a table", ALTER, ALLOWED),
    ("migrator", "drop a table", DROP, ALLOWED),
    ("app", "read rows", "SELECT id, name FROM clients", ALLOWED),
    ("app", "insert rows", NEW_CLIENT, ALLOWED),
    ("app", "update rows", "UPDATE clients SET name = 'Renamed'", ALLOWED),
    ("app", "delete rows", "DELETE FROM clients", ALLOWED),
    ("app", "create a table", CREATE, REFUSED),
    ("app", "create a temporary table", "CREATE TEMP TABLE at55_tmp (id int)", REFUSED),
    ("app", "alter a table", ALTER, REFUSED),
    ("app", "drop a table", DROP, REFUSED),
    ("app", "empty a table", "TRUNCATE clients", REFUSED),
    ("support", "read rows", "SELECT id, name FROM clients", ALLOWED),
    (
        "support",
        "read users without credentials",
        "SELECT id, email FROM users",
        ALLOWED,
    ),
    ("support", "insert rows", NEW_CLIENT, REFUSED),
    ("support", "update rows", "UPDATE clients SET name = 'Renamed'", REFUSED),
    ("support", "delete rows", "DELETE FROM clients", REFUSED),
    ("support", "create a table", CREATE, REFUSED),
    ("support", "alter a table", ALTER, REFUSED),
    ("support", "drop a table", DROP, REFUSED),
    ("support", "read all of users", "SELECT * FROM users", REFUSED),
]
# Stored credentials: the app reads them to sign people in, support never may.
for table, columns in SECRET_COLUMNS.items():
    for column in columns:
        read = f"SELECT {column} FROM {table}"
        POLICY.append(("app", f"read {table}.{column}", read, ALLOWED))
        POLICY.append(("support", f"read {table}.{column}", read, REFUSED))


@pytest.mark.usefixtures(roles_db.__name__)
@pytest.mark.parametrize(
    ("role", "statement", "allowed"),
    [
        pytest.param(
            role, sql, allowed, id=f"{role} {'can' if allowed else 'cannot'} {action}"
        )
        for role, action, sql, allowed in POLICY
    ],
)
def test_criterion_1_each_role_can_do_only_what_the_policy_allows(
    role, statement, allowed
):
    with _connect_as(role) as conn:
        if role == "support":
            # Support's sessions are read-only, a second guard that test_db_roles
            # covers. Turn it off so this checks what the grants themselves allow.
            conn.execute("SET default_transaction_read_only = off")
        # Always rolled back, so allowed changes leave nothing behind.
        with conn.transaction(force_rollback=True):
            if allowed:
                conn.execute(statement)
            else:
                with pytest.raises(psycopg.errors.InsufficientPrivilege):
                    conn.execute(statement)


# --- criterion 2: stored password hashes include the pepper ---------------------------


@pytest.fixture
def pepper(monkeypatch):
    """A generated pepper, set where the app reads it (PASSWORD_PEPPER)."""
    value = secrets.token_urlsafe(32)
    monkeypatch.setattr(settings, "PASSWORD_PEPPER", value)
    return value


@pytest.fixture
def invited_user(sign_in, db_session, pepper):
    """A user created by the app's invite flow. Returns (email, password, stored hash)."""
    admin, _ = sign_in(Role.ADMIN)
    email = f"{secrets.token_hex(6)}@example.test"
    invited = admin.post("/api/v1/users/invite", json={"email": email, "role": "staff"})
    assert invited.status_code == 201, invited.text
    password = secrets.token_urlsafe(18)
    accepted = TestClient(app).post(
        "/api/v1/auth/accept-invite",
        json={
            "token": invited.json()["invite_token"],
            "display_name": "Synthetic Invitee",
            "password": password,
        },
    )
    assert accepted.status_code == 201, accepted.status_code
    stored = db_session.execute(
        text("SELECT password_hash FROM users WHERE email = :email"), {"email": email}
    ).scalar_one()
    return email, password, stored


def sign_in_works(email, password) -> bool:
    response = TestClient(app).post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    )
    return response.status_code == 200


def test_criterion_2_the_stored_hash_is_argon2id_and_hides_the_secrets(
    invited_user, pepper
):
    _, password, stored = invited_user
    marked = stored.startswith(PEPPER_MARKER)
    assert marked, "the stored hash is not marked as peppered"
    hash_type = extract_parameters(stored.removeprefix(PEPPER_MARKER)).type
    assert hash_type == Type.ID
    contains_password = password in stored
    assert not contains_password, "the stored hash contains the password"
    contains_pepper = pepper in stored
    assert not contains_pepper, "the stored hash contains the pepper"


def test_criterion_2_the_hash_verifies_with_the_configured_pepper(invited_user):
    email, password, stored = invited_user
    verifies = verify_password(stored, password)
    assert verifies, "the right password and pepper did not verify"
    signed_in = sign_in_works(email, password)
    assert signed_in, "the user could not sign in"


@pytest.mark.parametrize(
    "other_pepper",
    [
        pytest.param(lambda: "", id="no pepper"),
        pytest.param(lambda: secrets.token_urlsafe(32), id="wrong pepper"),
    ],
)
def test_criterion_2_the_right_password_fails_without_the_right_pepper(
    invited_user, monkeypatch, other_pepper
):
    email, password, stored = invited_user
    monkeypatch.setattr(settings, "PASSWORD_PEPPER", other_pepper())
    verifies = verify_password(stored, password)
    assert not verifies, "the password verified without the configured pepper"
    signed_in = sign_in_works(email, password)
    assert not signed_in, "the user signed in without the configured pepper"


def test_criterion_2_a_copied_hash_alone_cannot_check_the_password(invited_user):
    # What someone with only a copy of the database could try: Argon2id directly.
    _, password, stored = invited_user
    argon2_part = stored.removeprefix(PEPPER_MARKER)
    try:
        PasswordHasher().verify(argon2_part, password)
        matched = True
    except VerifyMismatchError:
        matched = False
    assert not matched, "the password matched the hash without the pepper"
