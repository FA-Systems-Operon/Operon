# AI contribution: 50% or more AI-generated
"""Exercise migration 014 on copies of synthetic test rows."""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, ProgrammingError

MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "backend/migrations/014_add_profile_review_user_foreign_keys.sql"
).read_text()
DOWNGRADE = MIGRATION.split("/*")[1].split("*/")[0]


@pytest.fixture
def review_copy(db_session, profile_factory):
    profile_factory(approved=True)
    profile_factory()
    # Temporary copies shadow the test tables without copying their foreign keys.
    db_session.execute(
        text("CREATE TEMP TABLE users ON COMMIT DROP AS TABLE public.users")
    )
    db_session.execute(text("ALTER TABLE users ADD PRIMARY KEY (id)"))
    db_session.execute(
        text(
            "CREATE TEMP TABLE client_profile_versions ON COMMIT DROP "
            "AS TABLE public.client_profile_versions"
        )
    )
    return db_session


def test_upgrade_and_downgrade(review_copy):
    rows = text("SELECT * FROM client_profile_versions ORDER BY id")
    before = review_copy.execute(rows).all()
    review_copy.execute(text(MIGRATION))
    assert review_copy.execute(rows).all() == before

    for column in ("approved_by", "rejected_by"):
        with pytest.raises(IntegrityError), review_copy.begin_nested():
            review_copy.execute(
                text(f"UPDATE client_profile_versions SET {column} = :bad"),
                {"bad": uuid.uuid4()},
            )

    review_copy.execute(text(DOWNGRADE))
    review_copy.execute(
        text(
            "UPDATE client_profile_versions SET approved_by = :bad, rejected_by = :bad"
        ),
        {"bad": uuid.uuid4()},
    )


def test_orphans_are_reported_without_changing_rows(review_copy):
    approver, rejecter = uuid.uuid4(), uuid.uuid4()
    review_copy.execute(
        text(
            "UPDATE client_profile_versions SET approved_by = :bad WHERE approved_by IS NOT NULL"
        ),
        {"bad": approver},
    )
    review_copy.execute(
        text(
            "UPDATE client_profile_versions SET rejected_by = :bad WHERE approved_by IS NULL"
        ),
        {"bad": rejecter},
    )
    rows = text("SELECT * FROM client_profile_versions ORDER BY id")
    before = review_copy.execute(rows).all()
    with pytest.raises(ProgrammingError) as error, review_copy.begin_nested():
        review_copy.execute(text(MIGRATION))
    for row in before:
        column = "approved_by" if row.approved_by else "rejected_by"
        assert (
            f"client_profile_versions id={row.id} {column}={getattr(row, column)}"
            in str(error.value.orig)
        )
    assert review_copy.execute(rows).all() == before
