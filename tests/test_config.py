# AI contribution: 50% or more
from src.config import Settings


def test_settings_read_database_url_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite+pysqlite:///:memory:")
    monkeypatch.setenv("DEBUG", "false")
    settings = Settings()
    assert settings.DATABASE_URL == "sqlite+pysqlite:///:memory:"
    assert settings.DEBUG is False


def test_tables_are_created_at_startup_by_default(monkeypatch):
    monkeypatch.delenv("AUTO_CREATE_TABLES", raising=False)
    assert Settings().AUTO_CREATE_TABLES is True


def test_production_can_turn_off_creating_tables_at_startup(monkeypatch):
    # compose.prod.yaml sets this: the app's role there can't create tables.
    monkeypatch.setenv("AUTO_CREATE_TABLES", "false")
    assert Settings().AUTO_CREATE_TABLES is False
