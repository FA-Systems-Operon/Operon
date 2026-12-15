# AI contribution: 50% or more
"""compose.prod.yaml keeps the backend off the superuser."""

from pathlib import Path

COMPOSE_PROD = Path(__file__).resolve().parents[1] / "compose.prod.yaml"


def _backend_database_url() -> str:
    lines = [
        line.strip()
        for line in COMPOSE_PROD.read_text().splitlines()
        if line.strip().startswith("DATABASE_URL:")
    ]
    assert len(lines) == 1, "expected one DATABASE_URL, for the backend"
    return lines[0]


def test_backend_connects_as_the_app_role():
    url = _backend_database_url()
    assert "postgresql://operon_app:${OPERON_APP_PASSWORD" in url


def test_backend_does_not_use_the_superuser():
    url = _backend_database_url()
    assert "operon_user" not in url
    assert "POSTGRES_PASSWORD" not in url


def test_backend_does_not_create_tables_at_startup():
    assert 'AUTO_CREATE_TABLES: "false"' in COMPOSE_PROD.read_text()
