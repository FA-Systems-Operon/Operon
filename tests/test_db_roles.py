# AI contribution: 50% or more
"""Production database roles (#214).

Runs src.db_roles against its own scratch database with the real tables, then
connects as each role to check what it can and can't do. Roles are shared by every
database on a Postgres server, so these tests use their own role names and drop
them afterwards: they never touch operon_app & co. on a developer's machine.
"""

import functools
import runpy
import uuid
import warnings

import psycopg
import pytest
from sqlalchemy import create_engine, make_url
from sqlalchemy.exc import ProgrammingError
from tests.conftest import TEST_DATABASE_URL

from src import create_schema, db_roles
from src.db import Base

PREFIX = "operon_rolestest"
NAMES = db_roles.role_names(PREFIX)
PASSWORDS = {kind: f"{kind}-test-password" for kind in db_roles.ROLE_KINDS}

_test_url = make_url(TEST_DATABASE_URL).set(drivername="postgresql")
ROLES_DB_URL = _test_url.set(database=f"{_test_url.database}_roles")
ROLES_DB = ROLES_DB_URL.database
# An empty database, like a new production server.
FRESH_DB_URL = _test_url.set(database=f"{_test_url.database}_fresh")
FRESH_DB = FRESH_DB_URL.database


def _plain(url) -> str:
    return url.render_as_string(hide_password=False)


def _superuser(database: str = "postgres") -> psycopg.Connection:
    return psycopg.connect(_plain(_test_url.set(database=database)), autocommit=True)


def _role_url(kind: str, password: str | None = None, database_url=ROLES_DB_URL):
    return database_url.set(username=NAMES[kind], password=password or PASSWORDS[kind])


def _connect_as(
    kind: str, password: str | None = None, database_url=ROLES_DB_URL
) -> psycopg.Connection:
    url = _role_url(kind, password, database_url)
    return psycopg.connect(_plain(url), autocommit=True)


def _drop_roles_and_database() -> None:
    with _superuser() as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{FRESH_DB}" WITH (FORCE)')
        conn.execute(f'DROP DATABASE IF EXISTS "{ROLES_DB}" WITH (FORCE)')
        for name in NAMES.values():
            conn.execute(f'DROP ROLE IF EXISTS "{name}"')


@pytest.fixture(scope="module")
def roles_db():
    """A database with every app table, created by the superuser, then the roles."""
    _drop_roles_and_database()  # leftovers from an interrupted run
    with _superuser() as conn:
        conn.execute(f'CREATE DATABASE "{ROLES_DB}"')
    # Like production today: the superuser (via the app's create_all) owns the tables.
    engine = create_engine(_plain(ROLES_DB_URL.set(drivername="postgresql+psycopg")))
    Base.metadata.create_all(engine)
    engine.dispose()

    with _superuser(ROLES_DB) as conn:
        db_roles.apply_roles(conn, PASSWORDS, prefix=PREFIX)
    yield
    _drop_roles_and_database()


@pytest.fixture
def app_conn(roles_db):
    with _connect_as("app") as conn:
        yield conn


@pytest.fixture
def support_conn(roles_db):
    with _connect_as("support") as conn:
        yield conn


# Required by #214: the app role can't create, alter or drop tables.


def test_app_role_cannot_create_tables(app_conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute("CREATE TABLE app_made (id int)")


def test_app_role_cannot_create_temporary_tables(app_conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute("CREATE TEMPORARY TABLE app_scratch (id int)")


def test_app_role_cannot_alter_tables(app_conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute("ALTER TABLE clients ADD COLUMN extra int")


def test_app_role_cannot_drop_tables(app_conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute("DROP TABLE clients")


def test_app_role_cannot_truncate_tables(app_conn):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute("TRUNCATE clients")


def test_app_role_can_read_and_write_rows(app_conn):
    client_id = uuid.uuid4()
    app_conn.execute(
        "INSERT INTO clients (id, name) VALUES (%s, 'Synthetic Client')", (client_id,)
    )
    app_conn.execute("UPDATE clients SET name = 'Renamed' WHERE id = %s", (client_id,))
    name = app_conn.execute(
        "SELECT name FROM clients WHERE id = %s", (client_id,)
    ).fetchone()
    assert name == ("Renamed",)
    app_conn.execute("DELETE FROM clients WHERE id = %s", (client_id,))


# Required by #214: the read-only support role can't change data.


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO clients (id, name) VALUES (gen_random_uuid(), 'x')",
        "UPDATE clients SET name = 'x'",
        "DELETE FROM clients",
    ],
)
def test_support_role_cannot_change_data(support_conn, statement):
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        support_conn.execute(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO clients (id, name) VALUES (gen_random_uuid(), 'x')",
        "UPDATE clients SET name = 'x'",
        "DELETE FROM clients",
        "CREATE TABLE support_made (id int)",
    ],
)
def test_support_role_cannot_change_data_even_outside_read_only_mode(
    support_conn, statement
):
    # Read-only mode is only the first guard: support could turn it off itself.
    support_conn.execute("SET default_transaction_read_only = off")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        support_conn.execute(statement)


def test_support_role_can_read(support_conn):
    assert support_conn.execute("SELECT count(*) FROM clients").fetchone() is not None


# US 5.5: support can't read stored credentials. The app can, to sign people in.


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT password_hash FROM users",
        "SELECT token_hash FROM sessions",
        "SELECT csrf_token_hash FROM sessions",
        "SELECT token_hash FROM invitations",
        # "*" includes the hidden column, so it's refused too.
        "SELECT * FROM users",
    ],
)
def test_support_role_cannot_read_stored_credentials(support_conn, statement):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        support_conn.execute(statement)


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT id, email, display_name, role, is_active, created_at FROM users",
        "SELECT id, user_id, created_at, expires_at, revoked_at FROM sessions",
        (
            "SELECT id, email, initial_role, invited_by, expires_at, accepted_at"
            " FROM invitations"
        ),
    ],
)
def test_support_role_can_read_the_other_columns(support_conn, statement):
    assert support_conn.execute(statement).fetchall() == []


def test_app_role_can_still_read_stored_credentials(app_conn):
    app_conn.execute("SELECT password_hash FROM users")
    app_conn.execute("SELECT token_hash, csrf_token_hash FROM sessions")
    app_conn.execute("SELECT token_hash FROM invitations")


def test_hiding_credentials_does_nothing_for_a_missing_role(roles_db):
    with _superuser(ROLES_DB) as conn:
        db_roles.hide_secrets_from(conn, "operon_rolestest_nobody")


def test_a_column_added_later_stays_hidden_from_support_until_rerun(roles_db):
    # The README promises new columns on the credential tables are never exposed
    # by default: support only gets them once the roles script runs again.
    with _connect_as("migrator") as conn:
        conn.execute("ALTER TABLE users ADD COLUMN later_column text")
    try:
        with (
            _connect_as("support") as conn,
            pytest.raises(psycopg.errors.InsufficientPrivilege),
        ):
            conn.execute("SELECT later_column FROM users")
        # The app reads the whole table, so it sees the new column right away.
        with _connect_as("app") as conn:
            conn.execute("SELECT later_column FROM users")

        with _superuser(ROLES_DB) as conn:
            db_roles.apply_roles(conn, PASSWORDS, prefix=PREFIX)
        with _connect_as("support") as conn:
            assert conn.execute("SELECT later_column FROM users").fetchall() == []
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute("SELECT password_hash FROM users")
    finally:
        with _connect_as("migrator") as conn:
            conn.execute("ALTER TABLE users DROP COLUMN later_column")


# Ownership and future tables.


def test_migrator_owns_every_existing_table(roles_db):
    with _superuser(ROLES_DB) as conn:
        owners = conn.execute(
            "SELECT DISTINCT tableowner FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
    assert owners == [(NAMES["migrator"],)]


def test_migrator_owns_the_audit_trigger_function(roles_db):
    with _superuser(ROLES_DB) as conn:
        owner = conn.execute(
            "SELECT pg_get_userbyid(proowner) FROM pg_proc"
            " WHERE proname = 'prevent_audit_event_changes'"
        ).fetchone()
    assert owner == (NAMES["migrator"],)


def test_tables_the_migrator_creates_later_get_the_same_permissions(roles_db):
    with _connect_as("migrator") as conn:
        conn.execute("CREATE TABLE later_table (id serial PRIMARY KEY, note text)")
    try:
        with _connect_as("app") as conn:
            conn.execute("INSERT INTO later_table (note) VALUES ('synthetic')")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute("DROP TABLE later_table")
        with _connect_as("support") as conn:
            assert conn.execute("SELECT count(*) FROM later_table").fetchone() == (1,)
    finally:
        with _connect_as("migrator") as conn:
            conn.execute("DROP TABLE later_table")


def test_other_roles_cannot_connect(roles_db):
    # A role that isn't one of ours, like a developer's login, is refused.
    with _superuser() as conn:
        conn.execute("CREATE ROLE operon_rolestest_outsider LOGIN PASSWORD 'outsider'")
    try:
        url = ROLES_DB_URL.set(
            username="operon_rolestest_outsider", password="outsider"
        )
        with pytest.raises(psycopg.OperationalError, match="permission denied"):
            psycopg.connect(_plain(url)).close()
    finally:
        with _superuser() as conn:
            conn.execute("DROP ROLE operon_rolestest_outsider")


def test_rerunning_changes_passwords_and_keeps_permissions(roles_db):
    new_passwords = {
        kind: f"{password}-rotated" for kind, password in PASSWORDS.items()
    }
    with _superuser(ROLES_DB) as conn:
        db_roles.apply_roles(conn, new_passwords, prefix=PREFIX)
    try:
        with pytest.raises(psycopg.OperationalError):
            _connect_as("app").close()
        with (
            _connect_as("app", new_passwords["app"]) as conn,
            pytest.raises(psycopg.errors.InsufficientPrivilege),
        ):
            conn.execute("DROP TABLE clients")
        with (
            _connect_as("support", new_passwords["support"]) as conn,
            pytest.raises(psycopg.errors.InsufficientPrivilege),
        ):
            conn.execute("SELECT password_hash FROM users")
    finally:
        with _superuser(ROLES_DB) as conn:
            db_roles.apply_roles(conn, PASSWORDS, prefix=PREFIX)


class _RecordingConnection:
    """A connection that remembers the text of every statement sent through it."""

    def __init__(self, conn: psycopg.Connection):
        self._conn = conn
        self.statements: list[str] = []

    def execute(self, query, params=None):
        text = query if isinstance(query, str) else query.as_string(self._conn)
        self.statements.append(text)
        return self._conn.execute(query, params)

    def __getattr__(self, name):
        return getattr(self._conn, name)


def test_passwords_never_reach_the_server_in_plaintext(roles_db):
    # Statement text can end up in server logs and pg_stat_*, so only a
    # client-side SCRAM verifier may be sent, never the password itself.
    with _superuser(ROLES_DB) as conn:
        recording = _RecordingConnection(conn)
        db_roles.apply_roles(recording, PASSWORDS, prefix=PREFIX)
        stored = conn.execute(
            "SELECT rolname, rolpassword FROM pg_authid WHERE rolname = ANY(%s)",
            (list(NAMES.values()),),
        ).fetchall()

    sent = "\n".join(recording.statements)
    for password in PASSWORDS.values():
        assert password not in sent
    assert sent.count("'SCRAM-SHA-256$") == len(NAMES)
    assert len(stored) == len(NAMES)
    assert all(hashed.startswith("SCRAM-SHA-256$") for _, hashed in stored)
    # And the roles still log in with the original passwords.
    for kind in db_roles.ROLE_KINDS:
        _connect_as(kind).close()


# The command-line entry point.


def _set_env(monkeypatch, admin_url, passwords):
    monkeypatch.setenv("ADMIN_DATABASE_URL", admin_url)
    for kind, password in passwords.items():
        monkeypatch.setenv(f"OPERON_{kind.upper()}_PASSWORD", password)


SETTINGS = ["ADMIN_DATABASE_URL"] + [
    f"OPERON_{kind.upper()}_PASSWORD" for kind in db_roles.ROLE_KINDS
]


def test_main_requires_every_setting(monkeypatch):
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("OPERON_APP_PASSWORD", "only-this-one")
    with pytest.raises(SystemExit, match="ADMIN_DATABASE_URL") as error:
        db_roles.main()
    assert "OPERON_MIGRATOR_PASSWORD" in str(error.value)
    assert "OPERON_SUPPORT_PASSWORD" in str(error.value)
    assert "OPERON_APP_PASSWORD" not in str(error.value)


def test_main_refuses_shared_passwords(monkeypatch):
    _set_env(monkeypatch, "postgresql://unused", dict.fromkeys(PASSWORDS, "same"))
    with pytest.raises(SystemExit, match="its own password"):
        db_roles.main()


def test_main_sets_up_roles(roles_db, monkeypatch, capsys):
    # main() always uses the real role names; point it at the test names instead.
    monkeypatch.setattr(
        db_roles,
        "apply_roles",
        functools.partial(db_roles.apply_roles, prefix=PREFIX),
    )
    # The SQLAlchemy-style URL in .env works too.
    admin_url = _plain(ROLES_DB_URL.set(drivername="postgresql+psycopg"))
    _set_env(monkeypatch, admin_url, PASSWORDS)
    db_roles.main()
    assert f"Roles ready on {ROLES_DB}" in capsys.readouterr().out
    with (
        _connect_as("app") as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute("CREATE TABLE app_made (id int)")


def test_runs_as_a_command(monkeypatch):
    # python -m src.db_roles, as in the README. With no settings it stops early.
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)
    with warnings.catch_warnings():
        # runpy warns that src.db_roles is already imported (by this file).
        warnings.simplefilter("ignore", RuntimeWarning)
        with pytest.raises(SystemExit, match="Set ADMIN_DATABASE_URL"):
            runpy.run_module("src.db_roles", run_name="__main__")


# A new production database: roles first, then src.create_schema as the migrator.


@pytest.fixture
def fresh_db(roles_db):
    """An empty database with the roles set up, as after step 2 of the README."""
    with _superuser() as conn:
        conn.execute(f'CREATE DATABASE "{FRESH_DB}"')
    with _superuser(FRESH_DB) as conn:
        db_roles.apply_roles(conn, PASSWORDS, prefix=PREFIX)
    yield
    with _superuser() as conn:
        conn.execute(f'DROP DATABASE "{FRESH_DB}" WITH (FORCE)')


def _migrator_engine():
    url = _role_url("migrator", database_url=FRESH_DB_URL)
    return create_engine(_plain(url.set(drivername="postgresql+psycopg")))


def test_create_schema_as_migrator_makes_tables_the_app_can_use(fresh_db):
    engine = _migrator_engine()
    try:
        created = create_schema.create_schema(engine, support_role=NAMES["support"])
    finally:
        engine.dispose()
    assert set(created) == set(Base.metadata.tables)

    with _connect_as("app", database_url=FRESH_DB_URL) as conn:
        client_id = uuid.uuid4()
        conn.execute(
            "INSERT INTO clients (id, name) VALUES (%s, 'Synthetic')", (client_id,)
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DROP TABLE clients")
    with _connect_as("support", database_url=FRESH_DB_URL) as conn:
        assert conn.execute("SELECT count(*) FROM clients").fetchone() == (1,)
        # The tables are new, so this only holds because create_schema hides them.
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SELECT password_hash FROM users")
    with _superuser(FRESH_DB) as conn:
        owners = conn.execute(
            "SELECT DISTINCT tableowner FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
    assert owners == [(NAMES["migrator"],)]


def test_create_schema_twice_creates_nothing_the_second_time(fresh_db):
    engine = _migrator_engine()
    try:
        create_schema.create_schema(engine)
        assert create_schema.create_schema(engine) == []
    finally:
        engine.dispose()


def test_app_role_cannot_create_the_schema(fresh_db):
    # Why production can't create tables at startup and needs create_schema.
    url = _role_url("app", database_url=FRESH_DB_URL)
    engine = create_engine(_plain(url.set(drivername="postgresql+psycopg")))
    try:
        with pytest.raises(ProgrammingError, match="permission denied"):
            create_schema.create_schema(engine)
    finally:
        engine.dispose()


def test_create_schema_command(fresh_db, monkeypatch, capsys):
    url = _role_url("migrator", database_url=FRESH_DB_URL)
    monkeypatch.setenv("MIGRATOR_DATABASE_URL", _plain(url))
    with warnings.catch_warnings():
        # runpy warns that src.create_schema is already imported (by this file).
        warnings.simplefilter("ignore", RuntimeWarning)
        runpy.run_module("src.create_schema", run_name="__main__")
    assert capsys.readouterr().out.startswith(f"Created {len(Base.metadata.tables)}")
    create_schema.main()
    assert capsys.readouterr().out == "All tables already exist\n"


def test_create_schema_command_requires_the_migrator_url(monkeypatch):
    monkeypatch.delenv("MIGRATOR_DATABASE_URL", raising=False)
    with pytest.raises(SystemExit, match="MIGRATOR_DATABASE_URL"):
        create_schema.main()
