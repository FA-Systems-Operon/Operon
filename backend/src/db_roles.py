# AI contribution: 50% or more
"""Separate database roles for production (#214).

Three roles, so the running app can't change the schema and support can't change data:

- operon_migrator: owns the tables. The only role that creates, alters or drops them.
- operon_app: what the backend connects as. Reads and writes rows, no schema changes.
- operon_support: read-only, for a named person looking into a problem. It can't
  read stored credentials (password and token hashes, see SECRET_COLUMNS).

Run it as the Postgres superuser (POSTGRES_USER). It's safe to rerun, for example
to change a password or after tables were created by the superuser by mistake.
Passwords come from environment variables, so they don't end up in shell history:

    docker compose -f compose.prod.yaml run --rm \\
      -e ADMIN_DATABASE_URL -e OPERON_MIGRATOR_PASSWORD \\
      -e OPERON_APP_PASSWORD -e OPERON_SUPPORT_PASSWORD \\
      backend python -m src.db_roles

ADMIN_DATABASE_URL is the superuser's URL for the production database.
"""

import os

import psycopg
from psycopg import sql

ROLE_KINDS = ("migrator", "app", "support")

# Tables, views and sequences in "public" (r = table, p = partitioned table, v = view).
_OBJECTS_QUERY = """
    SELECT c.relname
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'public'
      AND (
        c.relkind IN ('r', 'p', 'v')
        -- Sequences owned by a column (serial, identity) move with their table.
        OR (c.relkind = 'S' AND NOT EXISTS (
            SELECT 1 FROM pg_depend d
            WHERE d.objid = c.oid AND d.deptype IN ('a', 'i')
        ))
      )
"""

_FUNCTIONS_QUERY = """
    SELECT p.oid::regprocedure::text
    FROM pg_proc p
    JOIN pg_namespace n ON n.oid = p.pronamespace
    WHERE n.nspname = 'public'
"""

# Stored credentials. The app needs them to sign people in, but support never does,
# so support can read every column of these tables except these (US 5.5).
SECRET_COLUMNS = {
    "users": ("password_hash",),
    "sessions": ("token_hash", "csrf_token_hash"),
    "invitations": ("token_hash",),
}


def role_names(prefix: str = "operon") -> dict[str, str]:
    """{"migrator": "operon_migrator", "app": "operon_app", "support": "operon_support"}"""
    return {kind: f"{prefix}_{kind}" for kind in ROLE_KINDS}


def _scram_verifier(conn: psycopg.Connection, role: str, password: str) -> str:
    """The password hashed on our side, as Postgres would store it.

    CREATE/ALTER ROLE ... PASSWORD sends its text to the server, where it can end up
    in the logs (log_statement = ddl, or any failed statement), pg_stat_activity and
    pg_stat_statements. Sending a "SCRAM-SHA-256$..." verifier instead keeps the
    plaintext out of all of them: Postgres stores a pre-hashed password as-is. Same
    thing psql's \\password does.
    """
    return conn.pgconn.encrypt_password(
        password.encode(), role.encode(), b"scram-sha-256"
    ).decode()


def apply_roles(
    conn: psycopg.Connection, passwords: dict[str, str], prefix: str = "operon"
) -> None:
    """Create or update the roles and their permissions on conn's database.

    conn must belong to a superuser. Everything happens in one transaction.
    The prefix only exists so tests can use their own role names (roles are
    shared by every database on the server).
    """
    names = role_names(prefix)
    migrator, app, support = (sql.Identifier(names[kind]) for kind in ROLE_KINDS)
    database = sql.Identifier(conn.info.dbname)

    def run(statement, *parts):
        conn.execute(sql.SQL(statement).format(*parts))

    with conn.transaction():
        for kind, name in names.items():
            exists = conn.execute(
                "SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)
            ).fetchone()
            run(
                "{} ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}",
                sql.SQL("ALTER" if exists else "CREATE"),
                sql.Identifier(name),
                sql.Literal(_scram_verifier(conn, name, passwords[kind])),
            )

        # Only our three roles (and the superuser) may connect or make temp tables.
        run("REVOKE ALL ON DATABASE {} FROM PUBLIC", database)
        run(
            "GRANT CONNECT ON DATABASE {} TO {}, {}, {}",
            database,
            migrator,
            app,
            support,
        )

        # Only the migrator may create objects in the schema.
        run("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        run("GRANT USAGE, CREATE ON SCHEMA public TO {}", migrator)
        run("GRANT USAGE ON SCHEMA public TO {}, {}", app, support)

        # Tables made before this (by the superuser, or by the app's startup
        # create_all) move to the migrator. An owner can always alter or drop
        # its tables, so the app role must never own any.
        for (name,) in conn.execute(_OBJECTS_QUERY).fetchall():
            run("ALTER TABLE public.{} OWNER TO {}", sql.Identifier(name), migrator)
        for (signature,) in conn.execute(_FUNCTIONS_QUERY).fetchall():
            # signature comes from Postgres already quoted, e.g. public.f(integer).
            run("ALTER FUNCTION {} OWNER TO {}", sql.SQL(signature), migrator)

        # Existing tables.
        run(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}",
            app,
        )
        run("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}", app)
        run("GRANT SELECT ON ALL TABLES IN SCHEMA public TO {}", support)

        # Tables the migrator creates later get the same permissions.
        run(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public"
            " GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}",
            migrator,
            app,
        )
        run(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public"
            " GRANT USAGE, SELECT ON SEQUENCES TO {}",
            migrator,
            app,
        )
        run(
            "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public"
            " GRANT SELECT ON TABLES TO {}",
            migrator,
            support,
        )

        hide_secrets_from(conn, names["support"])

        # A second guard for support: every transaction is read-only.
        run("ALTER ROLE {} SET default_transaction_read_only = on", support)


def hide_secrets_from(conn: psycopg.Connection, role: str) -> None:
    """Let role read the credential tables, minus the columns in SECRET_COLUMNS.

    conn must belong to a superuser or the tables' owner (operon_migrator).
    Postgres can't hide a column from a role that may read the whole table, so the
    table-wide permission is swapped for a list of the other columns. A column added
    later stays hidden until this runs again, which is the safe way round.
    Skips tables that don't exist yet, and does nothing if role doesn't exist.
    """
    if not conn.execute(
        "SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)
    ).fetchone():
        return
    for table, secrets in SECRET_COLUMNS.items():
        columns = [
            name
            for (name,) in conn.execute(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_schema = 'public' AND table_name = %s"
                " ORDER BY ordinal_position",
                (table,),
            ).fetchall()
        ]
        if not columns:
            continue
        table_id, role_id = sql.Identifier(table), sql.Identifier(role)
        conn.execute(
            sql.SQL("REVOKE SELECT ON public.{} FROM {}").format(table_id, role_id)
        )
        # Also clear any per-column permissions, in case someone granted a secret
        # column on its own.
        conn.execute(
            sql.SQL("REVOKE SELECT ({}) ON public.{} FROM {}").format(
                sql.SQL(", ").join(map(sql.Identifier, columns)), table_id, role_id
            )
        )
        visible = [name for name in columns if name not in secrets]
        conn.execute(
            sql.SQL("GRANT SELECT ({}) ON public.{} TO {}").format(
                sql.SQL(", ").join(map(sql.Identifier, visible)), table_id, role_id
            )
        )


def main() -> None:
    admin_url = os.environ.get("ADMIN_DATABASE_URL")
    passwords = {
        kind: os.environ.get(f"OPERON_{kind.upper()}_PASSWORD", "")
        for kind in ROLE_KINDS
    }
    missing = [
        f"OPERON_{kind.upper()}_PASSWORD" for kind, pw in passwords.items() if not pw
    ]
    if not admin_url:
        missing.insert(0, "ADMIN_DATABASE_URL")
    if missing:
        raise SystemExit(f"Set {', '.join(missing)}")
    if len(set(passwords.values())) < len(passwords):
        raise SystemExit("Each role needs its own password")

    # psycopg wants a plain postgresql:// URL, not SQLAlchemy's postgresql+psycopg://.
    admin_url = admin_url.replace("postgresql+psycopg://", "postgresql://", 1)
    with psycopg.connect(admin_url, autocommit=True) as conn:
        apply_roles(conn, passwords)
        print(f"Roles ready on {conn.info.dbname}: {', '.join(role_names().values())}")


if __name__ == "__main__":
    main()
