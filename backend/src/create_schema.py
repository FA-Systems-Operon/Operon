# AI contribution: 50% or more
"""Create missing tables as operon_migrator, for production.

In development the app creates missing tables itself when it starts. In production
it can't: it connects as operon_app, which isn't allowed to create tables, and
compose.prod.yaml sets AUTO_CREATE_TABLES=false. Run this instead, on a new
database and whenever a new table is added:

    export MIGRATOR_DATABASE_URL='postgresql://operon_migrator:<password>@postgres:5432/operon_prod'
    docker compose -f compose.prod.yaml run --rm -e MIGRATOR_DATABASE_URL \\
      backend python -m src.create_schema

Like startup, it only creates tables that don't exist yet. It never changes
existing ones: column changes still go in backend/migrations/*.sql. Afterwards it
hides stored credentials from operon_support again (see src.db_roles), since new
tables give support every column.
"""

import os

from sqlalchemy import Engine, create_engine, inspect

import src.models  # noqa: F401  (importing registers every table)
from src.db import Base, _psycopg_url
from src.db_roles import hide_secrets_from, role_names


def create_schema(
    bind: Engine, support_role: str = role_names()["support"]
) -> list[str]:
    """Create missing tables and return the names of the ones it created."""
    existing = set(inspect(bind).get_table_names())
    Base.metadata.create_all(bind=bind)
    with bind.begin() as conn:
        hide_secrets_from(conn.connection.driver_connection, support_role)
    return [t.name for t in Base.metadata.sorted_tables if t.name not in existing]


def main() -> None:
    url = os.environ.get("MIGRATOR_DATABASE_URL")
    if not url:
        raise SystemExit("Set MIGRATOR_DATABASE_URL (the operon_migrator role's URL)")
    engine = create_engine(_psycopg_url(url))
    try:
        created = create_schema(engine)
    finally:
        engine.dispose()
    if created:
        print(f"Created {len(created)} tables: {', '.join(created)}")
    else:
        print("All tables already exist")


if __name__ == "__main__":
    main()
